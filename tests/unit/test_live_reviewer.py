import json

import httpx
import pytest
from pydantic import ValidationError

from baseline.domain.models import ClaimDTO, DiscoveryCase, EntityRef, Evidence
from baseline.services.commands import LiveReviewer


def example():
    claim = ClaimDTO(
        id="claim", document_id="doc", subject=EntityRef(text="甲公司", entity_id="entity"),
        predicate="发布", object=EntityRef(text="免费工具"), event_status="actual",
        evidence=Evidence(quote="甲公司发布免费工具", start=0, end=9),
    )
    return DiscoveryCase(id="case", primary_entity_id="entity", subject_name="甲公司",
                         action="摘要不应作为事实输入", action_claim_ids=["claim"], action_claims=[claim])


def response(**changes):
    return {
        "name": "免费工具", "summary": "企业发布免费工具。", "mechanism": "暂无效果证据",
        "accepted": True, "conditions": [], "tags": [],
        "statement": {"actor": "企业", "action": "发布免费工具", "target": None,
                      "text": "企业发布免费工具。"},
        "supporting_claim_ids": {"case": ["claim"]}, **changes,
    }


def test_live_review_receives_claims_quotes_and_event_status(monkeypatch):
    requests = []

    def post(url, **kwargs):
        requests.append(kwargs["json"])
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"content": json.dumps(response())}}]})

    monkeypatch.setattr(httpx, "post", post)
    result = LiveReviewer("https://model.invalid/v1", "test").review([example()])
    payload = json.loads(requests[0]["messages"][1]["content"])
    assert payload[0]["actor"] == "甲公司"
    assert payload[0]["action_claims"][0]["event_status"] == "actual"
    assert payload[0]["action_claims"][0]["evidence"]["quote"] == "甲公司发布免费工具"
    assert "摘要不应作为事实输入" not in requests[0]["messages"][1]["content"]
    assert result.statement.text == "企业发布免费工具。"


def test_accepted_live_review_cannot_omit_complete_statement(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: httpx.Response(
        200, request=httpx.Request("POST", args[0]),
        json={"choices": [{"message": {"content": json.dumps(response(statement=None))}}]},
    ))
    with pytest.raises(ValidationError):
        LiveReviewer("https://model.invalid/v1", "test").review([example()])
