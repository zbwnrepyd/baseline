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
    return ExtractionResult.model_validate(payload)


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
        prompt_version: str = "v3",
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
            "evidence:{quote}，可选claim_kind、modality、event_time、qualifiers、"
            "causal_relation。subject和object的text保留原文提及，"
            "kind只使用company、person、product、unknown；"
            "代词或简称只有在文内上下文能明确指向同一主体时，才补充resolved_name为明确名称，"
            '例如subject:{"text":"他们","resolved_name":"甲公司","kind":"company"}；'
            "无依据不猜主体，"
            "不把泛称或动作句当作某个具体企业。claim_kind只允许event、metric、statement；"
            "modality只允许observed、reported、opinion、forecast、hypothesis；"
            "causal_relation只允许none、asserted、supported_by_comparison。"
            "qualifiers必须是JSON对象；不确定的可选字段直接省略，不要填null或自造枚举。"
            "case_drafts为数组，每项含subject_text、action、"
            "pattern_text和claim_refs:[{claim_index,role}]。"
            "subject_text必须与其action Claim的归一主体一致：优先使用resolved_name，"
            "否则使用原文明确的主体text。只有主体明确且发生实际行动才生成Case；"
            "观点、预测、无明确主体的陈述仍保留为Claim，没有行动时返回空案例数组。"
            "案例可选time_start、time_end、problem、target、mechanism_text、context、outcome_summary；"
            "可选字段只在原文证据支持时填写，没有依据就省略，不要求填满。"
            "action记录实际做法，mechanism_text保留原文机制解释的可能或推测性质，"
            "outcome_summary的结果只写明确证据，三者分开；不要将时间先后表述成因果。"
            "pattern_text去除公司、人物和产品专名、具体收入、媒体名，"
            "保留可比较的动作、对象、条件和可能机制。"
            "role为action、context、"
            "outcome或counter；claim_index是当前片段claims数组中从0开始的索引，"
            "必须小于该数组长度；每个案例至少引用一个action，背景和机制、结果、反例"
            "分别引用对应context、outcome、counter证据。引句必须逐字来自原文。"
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
