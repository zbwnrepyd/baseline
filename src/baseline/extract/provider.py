import copy
import json
from uuid import NAMESPACE_URL, uuid5

import httpx
from pydantic import ValidationError

from baseline.domain.models import ExtractionResult


def parse_result(payload, document_id, text, extractor_id, prompt_version):
    if not isinstance(payload, dict):
        raise TypeError("model extraction must be a JSON object")
    payload = copy.deepcopy(payload)
    if not isinstance(payload.get("claims"), list) or not isinstance(
        payload.get("case_drafts"), list
    ):
        raise TypeError("extraction requires claims and case_drafts arrays")
    payload.update(
        document_id=document_id, extractor_id=extractor_id, prompt_version=prompt_version
    )
    for claim in payload["claims"]:
        if not isinstance(claim, dict):
            raise TypeError("invalid claim")
        claim["document_id"] = document_id
        claim.pop("id", None)
        evidence = claim.get("evidence")
        if isinstance(evidence, dict):
            quote = evidence.get("quote")
            start = text.find(quote) if isinstance(quote, str) and quote else -1
            unique = start >= 0 and text.find(quote, start + 1) == -1
            evidence["start"] = start if unique else None
            evidence["end"] = start + len(quote) if unique else None
    result = ExtractionResult.model_validate(payload)
    for draft in result.case_drafts:
        if sum(ref.role == "action" for ref in draft.claim_refs) != 1:
            raise ValueError("each model case draft requires exactly one action claim")
    return result


def assign_draft_ids(result: ExtractionResult) -> ExtractionResult:
    occurrences: dict[str, int] = {}
    for draft in result.case_drafts:
        identity = {
            "document_id": result.document_id,
            "subject": draft.subject_text,
            "action": draft.action,
            "time_start": draft.time_start,
            "time_end": draft.time_end,
            "evidence": [
                {
                    "role": ref.role,
                    "quote": result.claims[ref.claim_index].evidence.quote,
                    "start": result.claims[ref.claim_index].evidence.start,
                }
                for ref in draft.claim_refs
            ],
        }
        key = json.dumps(identity, ensure_ascii=False, sort_keys=True)
        occurrences[key] = occurrences.get(key, 0) + 1
        draft.id = str(uuid5(NAMESPACE_URL, f"{key}:{occurrences[key]}"))
    return result


def chunks(text: str, size: int):
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind("\n", start, end)
            if boundary > start:
                end = boundary + 1
        yield start, text[start:end]
        start = end


class CompatibleExtractor:
    """Extract sourced claims through a configured OpenAI-compatible endpoint."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str = "",
        client: httpx.Client | None = None,
        prompt_version: str = "v4",
        chunk_size: int = 12000,
    ):
        if not base_url or not model:
            raise ValueError("MODEL_BASE_URL and MODEL_NAME are required for live extraction")
        if chunk_size < 1:
            raise ValueError("chunk_size must be positive")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.client = client
        self.prompt_version = prompt_version
        self.chunk_size = chunk_size

    def extract(self, document_id: str, text: str) -> ExtractionResult:
        if not text.strip():
            raise ValueError("document text is empty")
        prompt = (
            "从原文抽取有价值、有证据的陈述，覆盖商业行动、指标、主体关系及判断；"
            "陈述不是已验证事实。先确定行动主体，再抽取Claim并组装Case。"
            "只输出JSON对象：claims为数组，每项含subject:{text,kind},predicate,"
            "object:{text,kind},"
            "predicate只放关系或动作谓词，不把主语、宾语或完整句子重复塞进predicate；"
            "例如“甲公司上线购物助手乙”拆为subject=甲公司、predicate=上线、object=购物助手乙。"
            "evidence:{quote}，可选claim_kind、modality、event_status、event_time、qualifiers、"
            "causal_relation。subject和object的text保留原文提及，"
            "kind只使用company、person、product、unknown；"
            "代词或简称只有在文内上下文能明确指向同一主体时，才补充resolved_name为明确名称，"
            '例如subject:{"text":"他们","resolved_name":"甲公司","kind":"company"}；'
            "公司与其产品分别保留kind，不因产品归属于公司就把产品行动者替换为公司；"
            "文内明确执行行动的实体优先作主语。多主体列表不得解析成单个公司；"
            "能分别归属行动时拆成每个主体的Claim，无法明确归属时保留原称呼且不生成Case。"
            "无依据不猜主体，"
            "不把泛称或动作句当作某个具体企业。claim_kind只允许event、metric、statement；"
            "modality只允许observed、reported、opinion、forecast、hypothesis；"
            "event_status只允许actual、planned、negated、uncertain；"
            "modality描述来源如何作出陈述，event_status描述行动是否发生，两者独立。"
            "每个行动Claim必须填写event_status：actual仅表示原文称已发生或正在进行的行动，"
            "结果/指标Claim也填写event_status，实际观察值用actual，目标或预测值用planned或uncertain；"
            "planned表示拟、计划或尚待实施，negated表示未实施、否认采用或明确没有发生，"
            "uncertain表示是否发生无法确定。能力、愿景和口号不能当成实际行动。"
            "例如“报道甲公司拟收购乙公司”是modality=reported、event_status=planned，"
            "并不代表已经收购；这些陈述保留为Claim，但不生成实际采用该做法的Case。"
            "一个行动Claim只表达同一主体的一项核心行动，不把并列行动、"
            "跨年演变或多个事件压成一条；不同年份、不同动作必须拆成不同Claim和Case。"
            "同一行动持续跨年可保留起止时间，不按年份机械拆分；"
            "计划后来落地要分别保留计划与实施事件，不能改写为从计划时就已实施。"
            "causal_relation只允许none、asserted、supported_by_comparison。"
            "qualifiers必须是JSON对象；不确定的可选字段直接省略，不要填null或自造枚举。"
            "case_drafts为数组，每项含subject_text、action、"
            "claim_refs:[{claim_index,role}]，pattern_text可选。"
            "subject_text必须与其action Claim的归一主体一致：优先使用resolved_name，"
            "否则使用原文明确的主体text。只有主体明确且event_status=actual的实际行动才生成Case，"
            "其modality还必须为observed或reported；"
            "观点、预测、计划、否定及无明确主体的陈述仍保留为Claim，"
            "没有实际行动时返回空案例数组。"
            "案例可选time_start、time_end、problem、target、mechanism_text、context、outcome_summary；"
            "可选字段只在原文证据支持时填写，没有依据就省略，不要求填满。"
            "有明确目标人群、适用场景、问题或条件时提取target、context、problem，"
            "并在claim_refs关联支持这些字段的action或context证据；无依据留空。"
            "action记录实际做法，mechanism_text保留原文机制解释的可能或推测性质，"
            "outcome_summary的结果只写明确证据，三者分开；不要将时间先后表述成因果。"
            "pattern_text仅为可选的案例摘要，保留清楚的主体、动作、对象和证据边界，"
            "不强制删除主语，也不从单个案例编造跨案例模式。"
            "role为action、context、"
            "outcome或counter；claim_index是当前片段claims数组中从0开始的索引，"
            "必须小于该数组长度；每个Case恰好引用一个action Claim，"
            "该Claim就是案例的一项核心行动；背景和机制、结果、反例"
            "分别引用对应context、outcome、counter证据。引句必须逐字来自原文，"
            "不能只截取缺主语的谓语片段；引句包含明确行动者及代词所需的上文，"
            "以连续原文保留必要上下文，不拼接改写引句。"
        )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        claims, drafts, errors, origin = [], [], [], None
        for index, (offset, chunk) in enumerate(chunks(text, self.chunk_size)):
            request = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": chunk},
                ],
                "response_format": {"type": "json_object"},
            }
            for attempt in range(2):
                try:
                    if self.client:
                        response = self.client.post(
                            f"{self.base_url}/chat/completions",
                            headers=headers,
                            json=request,
                            timeout=90,
                        )
                    else:
                        with httpx.Client(timeout=90) as client:
                            response = client.post(
                                f"{self.base_url}/chat/completions", headers=headers, json=request
                            )
                    response.raise_for_status()
                except httpx.HTTPError as exc:
                    errors.append({"segment_index": index, "message": str(exc)})
                    result = None
                    break
                try:
                    payload = json.loads(response.json()["choices"][0]["message"]["content"])
                    result = parse_result(
                        payload, document_id, chunk, self.model, self.prompt_version
                    )
                    break
                except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
                    if attempt == 1:
                        errors.append({"segment_index": index, "message": str(exc)})
                        result = None
                    else:
                        details = (
                            exc.errors(
                                include_input=False, include_url=False, include_context=False
                            )
                            if isinstance(exc, ValidationError)
                            else [{"type": type(exc).__name__, "message": str(exc)}]
                        )
                        request["messages"].append(
                            {
                                "role": "user",
                                "content": "上一轮输出未通过结构校验。请按以下错误和原文重新生成完整JSON，"
                                "不要添加解释或自造字段值："
                                + json.dumps(details, ensure_ascii=False),
                            }
                        )
            if result is None:
                continue
            origin = origin or result.origin_hint
            for claim in result.claims:
                if claim.evidence.start is not None:
                    claim.evidence.start += offset
                    claim.evidence.end += offset
            for draft in result.case_drafts:
                for ref in draft.claim_refs:
                    ref.claim_index += len(claims)
            claims.extend(result.claims)
            drafts.extend(result.case_drafts)
        return assign_draft_ids(
            ExtractionResult(
                document_id=document_id,
                extractor_id=self.model,
                prompt_version=self.prompt_version,
                origin_hint=origin,
                claims=claims,
                case_drafts=drafts,
                errors=errors,
            )
        )
