import json

import httpx
import pytest


def test_live_provider_parses_response_and_locates_evidence():
    from baseline.extract.provider import CompatibleExtractor

    payload = {
        "claims": [
            {
                "subject": {"text": "甲"},
                "predicate": "推出",
                "object": {"text": "工具"},
                "evidence": {"quote": "甲推出工具"},
            }
        ],
        "case_drafts": [
            {
                "subject_text": "甲",
                "action": "推出工具",
                "claim_refs": [{"claim_index": 0, "role": "action"}],
            }
        ],
    }

    def handle(request):
        assert request.url.path == "/v1/chat/completions"
        assert json.loads(request.content)["model"] == "configured-model"
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(payload)}}]}
        )

    client = httpx.Client(transport=httpx.MockTransport(handle))
    extractor = CompatibleExtractor(
        base_url="https://example.test/v1", model="configured-model", api_key="test", client=client
    )
    result = extractor.extract("doc-1", "报道：甲推出工具。")
    assert result.claims[0].evidence.start == 3
    assert result.claims[0].review_state == "auto"
    assert result.case_drafts[0].claim_refs[0].claim_index == 0


def test_live_provider_marks_repeated_quote_for_review():
    from baseline.extract.provider import CompatibleExtractor

    payload = {
        "claims": [
            {
                "subject": {"text": "甲"},
                "predicate": "推出",
                "object": {"text": "工具"},
                "evidence": {"quote": "甲推出工具"},
            }
        ],
        "case_drafts": [],
    }
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(payload)}}]}
            )
        )
    )
    result = CompatibleExtractor(
        base_url="https://example.test/v1", model="model", api_key="test", client=client
    ).extract("doc-1", "甲推出工具。甲推出工具。")
    assert result.claims[0].evidence.start is None
    assert result.claims[0].review_state == "needs_review"


def test_live_provider_preserves_resolved_subject_and_evidence_backed_case_details():
    from baseline.extract.provider import CompatibleExtractor

    text = (
        "甲公司面向独立开发者，用户常难以估算成本。"
        "2026年3月，他们上线免费计算器供用户估算成本。"
        "报道认为，免费工具可能降低试用门槛。"
        "4月甲公司新增注册用户300人。同期甲公司的付费转化率没有提高。"
    )
    payload = {
        "claims": [
            {
                "subject": {"text": "甲公司", "kind": "company"},
                "predicate": "面向",
                "object": {"text": "独立开发者"},
                "evidence": {"quote": "甲公司面向独立开发者，用户常难以估算成本。"},
            },
            {
                "subject": {"text": "他们", "resolved_name": "甲公司", "kind": "company"},
                "predicate": "上线",
                "object": {"text": "免费计算器", "kind": "product"},
                "claim_kind": "event",
                "event_time": "2026-03",
                "event_status": "actual",
                "evidence": {
                    "quote": "甲公司面向独立开发者，用户常难以估算成本。"
                    "2026年3月，他们上线免费计算器供用户估算成本。"
                },
            },
            {
                "subject": {"text": "免费工具", "resolved_name": "免费计算器", "kind": "product"},
                "predicate": "可能降低",
                "object": {"text": "试用门槛"},
                "modality": "hypothesis",
                "evidence": {"quote": "报道认为，免费工具可能降低试用门槛。"},
            },
            {
                "subject": {"text": "甲公司", "kind": "company"},
                "predicate": "新增注册用户",
                "object": {"text": "300人"},
                "claim_kind": "metric",
                "evidence": {"quote": "4月甲公司新增注册用户300人。"},
            },
            {
                "subject": {"text": "甲公司", "kind": "company"},
                "predicate": "付费转化率",
                "object": {"text": "没有提高"},
                "claim_kind": "metric",
                "evidence": {"quote": "同期甲公司的付费转化率没有提高。"},
            },
        ],
        "case_drafts": [
            {
                "subject_text": "甲公司",
                "time_start": "2026-03",
                "time_end": "2026-04",
                "problem": "用户难以估算成本",
                "action": "上线免费计算器供用户估算成本",
                "target": "独立开发者",
                "mechanism_text": "免费工具可能降低试用门槛（报道推测）",
                "context": "面向独立开发者",
                "outcome_summary": "4月新增注册用户300人，同期付费转化率没有提高。",
                "pattern_text": "为难以估算成本的用户提供免费计算工具，可能降低试用门槛",
                "claim_refs": [
                    {"claim_index": 0, "role": "context"},
                    {"claim_index": 1, "role": "action"},
                    {"claim_index": 2, "role": "context"},
                    {"claim_index": 3, "role": "outcome"},
                    {"claim_index": 4, "role": "counter"},
                ],
            }
        ],
    }
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(payload)}}]}
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = CompatibleExtractor(
            base_url="https://example.test/v1", model="model", client=client
        ).extract("doc", text)

    assert result.errors == []
    assert len(requests) == 1
    assert requests[0]["messages"][1] == {"role": "user", "content": text}
    assert result.claims[1].subject.text == "他们"
    assert result.claims[1].subject.model_dump().get("resolved_name") == "甲公司"
    assert result.claims[1].subject.kind == "company"
    assert result.claims[1].evidence.quote == payload["claims"][1]["evidence"]["quote"]
    assert result.claims[1].evidence.start == 0
    assert result.claims[1].event_status == "actual"
    assert result.claims[2].subject.model_dump().get("resolved_name") == "免费计算器"
    assert result.claims[2].modality == "hypothesis"
    assert all(claim.causal_relation == "none" for claim in result.claims)
    draft = result.case_drafts[0]
    assert draft.subject_text == result.claims[1].subject.resolved_name
    for field in (
        "time_start",
        "time_end",
        "problem",
        "target",
        "mechanism_text",
        "context",
        "outcome_summary",
        "pattern_text",
    ):
        assert getattr(draft, field) == payload["case_drafts"][0][field]
    assert [ref.model_dump() for ref in draft.claim_refs] == payload["case_drafts"][0]["claim_refs"]
    assert result.prompt_version == "v4"
    prompt = requests[0]["messages"][0]["content"]
    assert all(
        instruction in prompt
        for instruction in (
            "先确定行动主体",
            "text保留原文提及",
            "resolved_name",
            "company、person、product、unknown",
            "无依据不猜主体",
            "泛称或动作句",
            "subject_text必须与其action Claim的归一主体一致",
            "只有主体明确且event_status=actual的实际行动才生成Case",
            "time_start、time_end、problem、target、mechanism_text、context、outcome_summary",
            "可选字段只在原文证据支持时填写",
            "结果只写明确证据",
            "不要将时间先后表述成因果",
            "同一主体的一项核心行动",
            "不同年份、不同动作必须拆成不同Claim和Case",
            "同一行动持续跨年可保留起止时间",
            "计划后来落地要分别保留计划与实施事件",
            "每个Case恰好引用一个action Claim",
            "modality描述来源如何作出陈述，event_status描述行动是否发生",
            "报道甲公司拟收购乙公司",
            "reported、event_status=planned",
            "并不代表已经收购",
            "未实施、否认采用或明确没有发生",
            "能力、愿景和口号",
            "公司与其产品分别保留kind",
            "多主体列表不得解析成单个公司",
            "引句包含明确行动者及代词所需的上文",
            "不强制删除主语",
            "引句必须逐字来自原文",
            "从0开始的索引",
        )
    )


@pytest.mark.parametrize(
    ("text", "predicate", "object_text", "event_status"),
    [
        ("报道甲公司拟收购乙公司。", "拟收购", "乙公司", "planned"),
        ("甲公司没有采用会员订阅。", "没有采用", "会员订阅", "negated"),
        ("甲公司声称有能力开设百家门店。", "声称有能力开设", "百家门店", "uncertain"),
    ],
)
def test_provider_preserves_non_actual_reported_claims_without_inventing_cases(
    text, predicate, object_text, event_status
):
    """Mock outputs verify the event-status contract, not live semantic classification."""
    from baseline.extract.provider import CompatibleExtractor

    payload = {
        "claims": [
            {
                "subject": {"text": "甲公司", "kind": "company"},
                "predicate": predicate,
                "object": {"text": object_text},
                "claim_kind": "event",
                "modality": "reported",
                "event_status": event_status,
                "evidence": {"quote": text},
            }
        ],
        "case_drafts": [],
    }
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(payload)}}]}
            )
        )
    ) as client:
        result = CompatibleExtractor(
            base_url="https://example.test/v1", model="model", client=client
        ).extract("doc", text)

    assert result.errors == []
    assert result.claims[0].modality == "reported"
    assert result.claims[0].event_status == event_status
    assert result.claims[0].evidence.quote == text
    assert result.case_drafts == []


def test_provider_keeps_product_company_and_unresolved_multiple_actors_distinct():
    """Supplied entity resolutions remain separate; this does not test model coreference."""
    from baseline.extract.provider import parse_result

    text = "甲公司推出小甲工具。它提供成本估算。甲公司、乙公司都表示将考虑合作。"
    payload = {
        "claims": [
            {
                "subject": {"text": "甲公司", "kind": "company"},
                "predicate": "推出",
                "object": {"text": "小甲工具", "kind": "product"},
                "event_status": "actual",
                "evidence": {"quote": "甲公司推出小甲工具。"},
            },
            {
                "subject": {"text": "它", "resolved_name": "小甲工具", "kind": "product"},
                "predicate": "提供",
                "object": {"text": "成本估算"},
                "evidence": {"quote": "甲公司推出小甲工具。它提供成本估算。"},
            },
            {
                "subject": {"text": "甲公司、乙公司", "kind": "unknown"},
                "predicate": "表示将考虑",
                "object": {"text": "合作"},
                "event_status": "planned",
                "evidence": {"quote": "甲公司、乙公司都表示将考虑合作。"},
            },
        ],
        "case_drafts": [
            {
                "subject_text": "甲公司",
                "action": "推出小甲工具",
                "claim_refs": [{"claim_index": 0, "role": "action"}],
            }
        ],
    }
    result = parse_result(payload, "doc", text, "model", "v4")

    assert result.claims[0].subject.kind == "company"
    assert result.claims[0].object.kind == "product"
    assert result.claims[1].subject.resolved_name == "小甲工具"
    assert result.claims[1].subject.kind == "product"
    assert result.claims[1].evidence.start == 0
    assert result.claims[2].subject.kind == "unknown"
    assert result.claims[2].subject.resolved_name is None
    assert len(result.case_drafts) == 1


def test_live_retry_explains_schema_errors_without_repeating_invalid_values():
    from baseline.extract.provider import CompatibleExtractor

    valid = {
        "claims": [
            {
                "subject": {"text": "甲"},
                "predicate": "推出",
                "object": {"text": "工具"},
                "claim_kind": "event",
                "causal_relation": "none",
                "evidence": {"quote": "甲推出工具"},
            }
        ],
        "case_drafts": [],
    }
    invalid = json.loads(json.dumps(valid))
    invalid["claims"][0]["claim_kind"] = "unsupported-kind"
    invalid["claims"][0]["causal_relation"] = "unsupported-cause"
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        corrected = False
        if len(requests) == 2:
            feedback = body["messages"][-1]["content"]
            corrected = all(
                value in feedback
                for value in (
                    "claim_kind",
                    "event",
                    "metric",
                    "statement",
                    "causal_relation",
                    "none",
                    "asserted",
                    "supported_by_comparison",
                )
            )
            assert "unsupported-kind" not in feedback
            assert "unsupported-cause" not in feedback
        output = valid if corrected else invalid
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(output)}}]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = CompatibleExtractor(
            base_url="https://example.test/v1", model="model", client=client
        ).extract("document", "甲推出工具。")

    assert len(requests) == 2
    assert result.errors == []
    assert result.claims[0].claim_kind == "event"
    assert result.claims[0].causal_relation == "none"
