from fastapi.testclient import TestClient

from baseline.domain.models import ClaimDTO, DocumentDTO, EntityRef, Evidence, ExtractionResult
from baseline.store.sqlite import SQLiteRepository


def test_api_returns_source_evidence_from_persisted_claim(tmp_path):
    from baseline.api.server import create_app

    repo = SQLiteRepository(tmp_path / "baseline.sqlite3")
    doc = repo.save_document(
        DocumentDTO(
            title="原始采访",
            raw_text="甲推出免费工具。",
            normalized_text="甲推出免费工具。",
            content_hash="sample-hash",
            source_url="https://example.org/article",
        )
    )
    claim = ClaimDTO(
        document_id=doc.id,
        subject=EntityRef(text="甲"),
        predicate="推出",
        object=EntityRef(text="免费工具"),
        evidence=Evidence(quote="甲推出免费工具", start=0, end=7),
    )
    claim_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim]))[0]
    client = TestClient(create_app(repository=repo))

    assert client.get("/api/health").json()["status"] == "ok"
    result = client.get(f"/api/evidence/{claim_id}")
    assert result.status_code == 200
    assert result.json()["quote"] == "甲推出免费工具"
    assert result.json()["document_id"] == doc.id
    assert result.json()["source_url"] == "https://example.org/article"


def test_api_returns_404_for_missing_evidence(tmp_path):
    from baseline.api.server import create_app

    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "baseline.sqlite3")))
    assert client.get("/api/evidence/does-not-exist").status_code == 404


def test_api_imports_text_and_deduplicates_content(tmp_path):
    from baseline.api.server import create_app

    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "baseline.sqlite3")))
    body = {"title": "第一篇", "text": "这是一篇真实输入的文章正文。"}
    first = client.post("/api/documents", json=body)
    duplicate = client.post("/api/documents", json=body)
    assert first.status_code == 201
    assert duplicate.status_code == 201
    assert first.json()["id"] == duplicate.json()["id"]
    assert len(client.get("/api/documents").json()) == 1


def test_fixture_demo_produces_traceable_baseline_and_preserves_exclusion(tmp_path):
    from baseline.api.server import create_app

    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "demo.sqlite3")))
    response = client.post("/api/demo", json={})
    assert response.status_code == 200, response.text
    assert response.json()["mode"] == "fixture"
    assert response.json()["document_count"] >= 3
    patterns = client.get("/api/patterns").json()
    active = next(pattern for pattern in patterns if pattern["status"] == "active")
    case_id = active["case_links"][0]["case_id"]
    case = client.get(f"/api/cases/{case_id}").json()
    assert client.get(f"/api/evidence/{case['action_claim_ids'][0]}").status_code == 200
    feedback = {
        "target_type": "pattern",
        "target_id": active["id"],
        "operation": "exclude_case",
        "payload": {"case_id": case_id},
    }
    assert client.post("/api/feedback", json=feedback).status_code == 200
    assert client.get(f"/api/patterns/{active['id']}").json()["status"] == "disputed"
    assert client.post("/api/discover", json={"mode": "fixture"}).status_code == 200
    updated = client.get(f"/api/patterns/{active['id']}").json()
    assert (
        next(link for link in updated["case_links"] if link["case_id"] == case_id)["membership"]
        == "excluded"
    )
    assert client.get("/api/search", params={"query": "免费"}).json()["cases"]


def test_live_processing_requires_explicit_model_configuration(tmp_path, monkeypatch):
    from baseline.api.server import create_app

    monkeypatch.delenv("MODEL_BASE_URL", raising=False)
    monkeypatch.delenv("MODEL_NAME", raising=False)
    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "live.sqlite3")))
    document = client.post("/api/documents", json={"title": "输入", "text": "真实文章"}).json()
    response = client.post("/api/process", json={"document_id": document["id"], "mode": "live"})
    assert response.status_code == 400
    assert "MODEL_BASE_URL" in response.json()["detail"]


def test_reprocessing_invalidates_published_patterns_until_rediscovery(tmp_path):
    from baseline.api.server import create_app

    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "reprocess.sqlite3")))
    assert client.post("/api/demo").status_code == 200
    pattern = next(
        item for item in client.get("/api/patterns").json() if item["status"] == "active"
    )
    document = client.get("/api/documents").json()[0]
    assert (
        client.post(
            "/api/process", json={"document_id": document["id"], "mode": "fixture"}
        ).status_code
        == 200
    )
    assert client.get(f"/api/patterns/{pattern['id']}").json()["status"] == "disputed"
    assert client.post("/api/discover", json={"mode": "fixture"}).status_code == 200
    assert client.get(f"/api/patterns/{pattern['id']}").json()["status"] == "active"


def test_case_drafts_can_be_inspected_for_manual_split(tmp_path):
    from baseline.api.server import create_app

    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "drafts.sqlite3")))
    assert client.post("/api/demo").status_code == 200
    case = client.get("/api/cases").json()[0]
    drafts = client.get(f"/api/cases/{case['id']}/drafts")
    assert drafts.status_code == 200
    assert len(drafts.json()) == 1
    assert drafts.json()[0]["case_id"] == case["id"]
    assert drafts.json()[0]["draft"]["id"]
    assert client.get("/api/cases/missing/drafts").status_code == 404
