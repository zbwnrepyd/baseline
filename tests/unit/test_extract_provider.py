import json

import httpx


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
                "evidence": {"quote": "2026年3月，他们上线免费计算器供用户估算成本。"},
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
    assert result.claims[1].evidence.start == text.index("2026年3月")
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
    assert result.prompt_version == "v3"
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
            "只有主体明确且发生实际行动才生成Case",
            "time_start、time_end、problem、target、mechanism_text、context、outcome_summary",
            "可选字段只在原文证据支持时填写",
            "结果只写明确证据",
            "不要将时间先后表述成因果",
            "去除公司、人物和产品专名、具体收入、媒体名",
            "动作、对象、条件和可能机制",
            "引句必须逐字来自原文",
            "从0开始的索引",
        )
    )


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
