import json

import httpx
import pytest

from baseline.extract import FixtureExtractor, extract_document
from baseline.extract.provider import CompatibleExtractor
from baseline.ingest import import_text
from baseline.store.sqlite import SQLiteRepository


def payload(quote):
    return {
        "claims": [
            {
                "subject": {"text": "甲"},
                "predicate": "推出",
                "object": {"text": "工具"},
                "event_status": "actual",
                "evidence": {"quote": quote},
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


def test_live_retries_invalid_json_then_maps_segment_offsets_and_indices():
    responses = iter(
        ["bad json", json.dumps(payload("甲推出工具")), json.dumps(payload("乙推出工具"))]
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": next(responses)}}]}
            )
        )
    )
    extractor = CompatibleExtractor(
        base_url="https://example.test/v1", model="test", client=client, chunk_size=8
    )
    text = "甲推出工具。\n\n乙推出工具。"
    result = extractor.extract("doc", text)
    assert [c.evidence.start for c in result.claims] == [0, 8]
    assert [d.claim_refs[0].claim_index for d in result.case_drafts] == [0, 1]


def test_live_retries_multi_action_draft_and_preserves_separate_event_times():
    text = "2020年甲公司推出工具。2026年甲公司收购乙公司。"
    claims = [
        {
            "subject": {"text": "甲公司", "kind": "company"},
            "predicate": "推出",
            "object": {"text": "工具", "kind": "product"},
            "claim_kind": "event",
            "modality": "reported",
            "event_status": "actual",
            "event_time": "2020",
            "evidence": {"quote": "2020年甲公司推出工具。"},
        },
        {
            "subject": {"text": "甲公司", "kind": "company"},
            "predicate": "收购",
            "object": {"text": "乙公司", "kind": "company"},
            "claim_kind": "event",
            "modality": "reported",
            "event_status": "actual",
            "event_time": "2026",
            "evidence": {"quote": "2026年甲公司收购乙公司。"},
        },
    ]
    invalid = {
        "claims": claims,
        "case_drafts": [
            {
                "subject_text": "甲公司",
                "action": "推出工具后收购乙公司",
                "claim_refs": [
                    {"claim_index": 0, "role": "action"},
                    {"claim_index": 1, "role": "action"},
                ],
            }
        ],
    }
    corrected = {
        "claims": claims,
        "case_drafts": [
            {
                "subject_text": "甲公司",
                "action": "推出工具",
                "time_start": "2020",
                "claim_refs": [{"claim_index": 0, "role": "action"}],
            },
            {
                "subject_text": "甲公司",
                "action": "收购乙公司",
                "time_start": "2026",
                "claim_refs": [{"claim_index": 1, "role": "action"}],
            },
        ],
    }
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        output = invalid if len(requests) == 1 else corrected
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(output)}}]}
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = CompatibleExtractor(
            base_url="https://example.test/v1", model="model", client=client
        ).extract("doc", text)

    assert len(requests) == 2
    assert "exactly one action claim" in requests[1]["messages"][-1]["content"]
    assert result.errors == []
    assert [draft.time_start for draft in result.case_drafts] == ["2020", "2026"]
    assert [draft.claim_refs[0].claim_index for draft in result.case_drafts] == [0, 1]
    assert [claim.event_time for claim in result.claims] == ["2020", "2026"]


def test_invalid_atomic_draft_keeps_document_retryable(tmp_path):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    doc = import_text(repo, "报道", "甲推出工具。")
    invalid = payload("甲推出工具")
    invalid["case_drafts"][0]["claim_refs"].append({"claim_index": 0, "role": "action"})
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(invalid)}}]}
            )
        )
    ) as client:
        result = extract_document(
            repo,
            doc.id,
            CompatibleExtractor(base_url="https://example.test/v1", model="model", client=client),
        )

    assert len(result.errors) == 1
    assert "exactly one action claim" in result.errors[0].message
    assert result.case_drafts == []
    assert repo.get_document(doc.id).status == "failed"
    assert repo.list_case_drafts(doc.id) == []


def test_fixture_results_and_failure_status_can_retry(tmp_path):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    doc = import_text(repo, "报道", "甲推出工具。")
    fixture = FixtureExtractor({"甲推出工具。": payload("甲推出工具")})
    with pytest.raises(ValueError):
        extract_document(repo, doc.id, FixtureExtractor({}))
    assert repo.get_document(doc.id).status == "failed"
    result = extract_document(repo, doc.id, fixture)
    assert result.extractor_id == "fixture"
    assert repo.get_document(doc.id).status == "processed"
    assert len(repo.list_claims(doc.id)) == len(result.case_drafts) == 1


def test_partial_failure_saves_success_and_leaves_document_retryable(tmp_path):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    doc = import_text(repo, "报道", "甲推出工具。\n\n乙推出工具。")
    responses = iter([json.dumps(payload("甲推出工具")), "invalid", "invalid"])
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": next(responses)}}]}
            )
        )
    )
    extractor = CompatibleExtractor(
        base_url="https://example.test/v1", model="test", client=client, chunk_size=8
    )
    result = extract_document(repo, doc.id, extractor)
    assert len(result.claims) == 1
    assert len(result.errors) == 1
    assert result.errors[0].segment_index == 1
    assert len(repo.list_claims(doc.id)) == 1
    assert repo.get_document(doc.id).status == "failed"
    assert "segment 2" in repo.get_document(doc.id).error


def test_reextract_preserves_draft_identity(tmp_path):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    doc = import_text(repo, "报道", "甲推出工具。")
    fixture = FixtureExtractor({"甲推出工具。": payload("甲推出工具")})
    extract_document(repo, doc.id, fixture)
    first_id = repo.list_case_drafts(doc.id)[0].draft.id
    extract_document(repo, doc.id, fixture)
    assert repo.list_case_drafts(doc.id)[0].draft.id == first_id


def test_extraction_persists_origin_hint(tmp_path):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    doc = import_text(repo, "报道", "甲推出工具。")
    result = payload("甲推出工具")
    result["origin_hint"] = "创始人访谈"
    extract_document(repo, doc.id, FixtureExtractor({"甲推出工具。": result}))
    assert repo.get_document(doc.id).origin_hint == "创始人访谈"


def test_provider_ignores_claim_ids_supplied_by_model(tmp_path):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    first_doc = import_text(repo, "第一篇", "甲推出工具。")
    first_result = payload("甲推出工具")
    extract_document(repo, first_doc.id, FixtureExtractor({"甲推出工具。": first_result}))
    existing_id = repo.list_claims(first_doc.id)[0].id
    second_doc = import_text(repo, "第二篇", "另一篇：甲推出工具。")
    second_result = payload("甲推出工具")
    second_result["claims"][0]["id"] = existing_id
    result = extract_document(
        repo, second_doc.id, FixtureExtractor({"另一篇：甲推出工具。": second_result})
    )
    assert result.claims[0].id is None
    assert repo.list_claims(first_doc.id)[0].id == existing_id
    assert repo.list_claims(second_doc.id)[0].id != existing_id
