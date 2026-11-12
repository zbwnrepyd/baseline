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
