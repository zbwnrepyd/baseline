from fastapi.testclient import TestClient

from baseline.api.server import create_app
from baseline.domain.models import (
    CaseDTO,
    ClaimDTO,
    EntityRef,
    Evidence,
    ExtractionResult,
    PatternDTO,
)
from baseline.store.sqlite import SQLiteRepository


def test_text_import_without_title_uses_first_line_and_preserves_text(tmp_path):
    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "db.sqlite")))
    text = "\n  一段材料的开头  \n第二行"
    first = client.post("/api/documents", json={"text": text})
    assert first.status_code == 201
    assert first.json()["title"] == "一段材料的开头"
    assert first.json()["raw_text"] == text
    again = client.post("/api/documents", json={"text": text, "title": "另一个标题"})
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["title"] == "一段材料的开头"
    assert client.post("/api/documents", json={"text": " \n "}).status_code == 400


def test_document_browse_filters_paginates_and_omits_full_text(tmp_path):
    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "db.sqlite")))
    for index in range(25):
        assert client.post("/api/documents", json={"text": f"资料 {index:02d} 正文"}).status_code == 201
    first = client.get("/api/library/documents", params={"query": "资料", "limit": 20}).json()
    second = client.get("/api/library/documents", params={"query": "资料", "limit": 20, "offset": 20}).json()
    assert first["total"] == second["total"] == 25
    assert first["has_more"] is True and second["has_more"] is False
    assert len(first["items"]) == 20 and len(second["items"]) == 5
    assert not ({x["id"] for x in first["items"]} & {x["id"] for x in second["items"]})
    assert "raw_text" not in first["items"][0]
    assert "normalized_text" not in first["items"][0]
    assert client.get("/api/library/documents", params={"claim_id": "invalid"}).status_code == 400


def test_browse_search_matches_original_quotes_and_unicode_casefold(tmp_path):
    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "db.sqlite")))
    client.post("/api/documents", json={"text": '他说 "Hello world"，走过 Straße。'})
    assert client.get("/api/library/documents", params={"query": '"Hello world"'}).json()["total"] == 1
    assert client.get("/api/library/documents", params={"query": "STRASSE"}).json()["total"] == 1


def test_browse_relationships_and_origin_groups(tmp_path):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    client = TestClient(create_app(repository=repo))
    document = client.post("/api/documents", json={"text": "甲推出工具"}).json()
    doc = repo.get_document(document["id"])
    doc.origin_group_id = "external-origin"
    repo.update_document(doc)
    claim = ClaimDTO(document_id=doc.id, subject=EntityRef(text="甲"), predicate="推出",
                     object=EntityRef(text="工具"), evidence=Evidence(quote="甲推出工具", start=0, end=5))
    claim_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim]))[0]
    case = CaseDTO(primary_entity_id="entity-a", subject_name="甲", action="推出工具", action_claim_ids=[claim_id])
    repo.save_case(case)
    pattern = PatternDTO(name="工具", summary="概述", mechanism="解释")
    from baseline.domain.models import PatternCaseLink
    pattern.case_links = [PatternCaseLink(case_id=case.id)]
    repo.save_pattern(pattern)
    claims = client.get("/api/library/claims", params={"document_id": doc.id}).json()
    assert claims["items"][0]["document_title"] == doc.title
    cases = client.get("/api/library/cases", params={"claim_id": claim_id}).json()
    assert [item["id"] for item in cases["items"]] == [case.id]
    patterns = client.get("/api/library/patterns", params={"case_id": case.id}).json()
    assert [item["id"] for item in patterns["items"]] == [pattern.id]
    assert "witnesses" not in patterns["items"][0]
    groups = client.get("/api/origin-groups").json()
    assert groups["items"] == [{"id": "external-origin", "title": doc.title}]
