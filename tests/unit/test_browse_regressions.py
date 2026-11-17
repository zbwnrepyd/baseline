import pytest
from fastapi.testclient import TestClient

from baseline.api.server import create_app
from baseline.cases import build_for_document
from baseline.domain.models import (
    CaseDraft,
    ClaimDTO,
    ClaimRef,
    DocumentDTO,
    EntityRef,
    Evidence,
    ExtractionResult,
    PatternCaseLink,
    PatternDTO,
)
from baseline.resolve import resolve_document
from baseline.store.sqlite import SQLiteRepository


def _prepare(repo, title):
    text = "甲公司推出免费工具。"
    document = repo.save_document(DocumentDTO(
        title=title, raw_text=text, normalized_text=text,
        content_hash=title, origin_group_id=title,
    ))
    claim = ClaimDTO(
        document_id=document.id, subject=EntityRef(text="甲公司", kind="company"),
        event_status="actual", predicate="推出", object=EntityRef(text="免费工具"),
        evidence=Evidence(quote=text, start=0, end=len(text)),
    )
    draft = CaseDraft(
        subject_text="甲公司", time_start="2026-01", time_end="2026-01",
        action="推出免费工具", pattern_text="推出免费工具",
        claim_refs=[ClaimRef(claim_index=0, role="action")],
    )
    repo.save_extraction(ExtractionResult(document_id=document.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, document.id)
    return document, draft, claim


@pytest.mark.parametrize("view", ["cases", "document_count"])
def test_forecast_document_does_not_inherit_shared_case(tmp_path, view):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    first, draft, claim = _prepare(repo, "one")
    second, _, _ = _prepare(repo, "two")
    case_id = build_for_document(repo, first.id)[0]
    assert build_for_document(repo, second.id) == [case_id]

    claim.modality = "forecast"
    repo.save_extraction(ExtractionResult(document_id=first.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, first.id)
    assert build_for_document(repo, first.id) == []
    assert repo.list_case_drafts(first.id)[0].case_id == case_id
    client = TestClient(create_app(repository=repo))
    report = client.get(f"/api/documents/{first.id}/processing").json()
    assert report["case_count"] == 0

    if view == "cases":
        first_cases = client.get("/api/library/cases", params={"document_id": first.id}).json()
        second_cases = client.get("/api/library/cases", params={"document_id": second.id}).json()
        assert first_cases["items"] == []
        assert [case["id"] for case in second_cases["items"]] == [case_id]
    else:
        documents = client.get("/api/library/documents").json()["items"]
        counts = {document["id"]: document["case_count"] for document in documents}
        assert counts[first.id] == 0
        assert counts[second.id] == 1


def test_excluded_pattern_is_not_listed_as_case_member(tmp_path):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    document, _, _ = _prepare(repo, "one")
    case_id = build_for_document(repo, document.id)[0]
    included = PatternDTO(name="included", summary="summary", mechanism="mechanism",
                          case_links=[PatternCaseLink(case_id=case_id, membership="member")])
    excluded = PatternDTO(name="excluded", summary="summary", mechanism="mechanism",
                          case_links=[PatternCaseLink(case_id=case_id, membership="excluded")])
    repo.save_pattern(included)
    repo.save_pattern(excluded)
    client = TestClient(create_app(repository=repo))
    page = client.get("/api/library/patterns", params={"case_id": case_id}).json()
    assert [pattern["id"] for pattern in page["items"]] == [included.id]
    assert page["total"] == 1


@pytest.mark.parametrize("query", ['说 "Hello"', "STRASSE"])
def test_document_search_matches_display_text_and_unicode_casefold(tmp_path, query):
    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "db.sqlite")))
    document = client.post("/api/documents", json={"title": "标题", "text": '他说 "Hello"，走在 Straße 上。'}).json()
    page = client.get("/api/library/documents", params={"query": query}).json()
    assert [item["id"] for item in page["items"]] == [document["id"]]
    assert page["total"] == 1
