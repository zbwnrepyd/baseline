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
