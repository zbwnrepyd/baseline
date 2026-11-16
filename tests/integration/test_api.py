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
    assert result.json()["claim"]["predicate"] == "推出"
    assert client.get(f"/api/claims/{claim_id}").json()["evidence"]["quote"] == "甲推出免费工具"
    batch = client.post("/api/evidence/batch", json={"claim_ids": [claim_id, "missing"]})
    assert batch.status_code == 200
    assert batch.json()["results"] == [result.json()]
    assert batch.json()["errors"][0]["claim_id"] == "missing"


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


def test_case_and_pattern_lists_can_read_beyond_first_page(tmp_path):
    from baseline.api.server import create_app
    from baseline.domain.models import CaseDTO, PatternDTO

    repo = SQLiteRepository(tmp_path / "pages.sqlite3")
    for index in range(101):
        repo.save_case(CaseDTO(id=f"case-{index}", primary_entity_id=f"entity-{index}", action="行动"))
        repo.save_pattern(PatternDTO(id=f"pattern-{index}", name="模式", summary="概述", mechanism="机制"))
    client = TestClient(create_app(repository=repo))
    for path, last_id in (("/api/cases", "case-100"), ("/api/patterns", "pattern-100")):
        assert len(client.get(path, params={"limit": 100}).json()) == 100
        last_page = client.get(path, params={"limit": 100, "offset": 100})
        assert last_page.status_code == 200
        assert [item["id"] for item in last_page.json()] == [last_id]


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
    assert client.get(f"/api/patterns/{active['id']}").json()["status"] == "needs_recompute"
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


def test_fixture_extraction_preserves_document_source_type(tmp_path):
    from baseline.services.commands import CommandService
    from baseline.services.demo import demo_records

    repo = SQLiteRepository(tmp_path / "source-type.sqlite3")
    service = CommandService(repo)
    sample = demo_records()[0]
    document = service.import_document(title=sample.title, text=sample.text)
    document.source_kind = "official"
    repo.update_document(document)
    service.process(document.id, "fixture")
    saved = repo.get_document(document.id)
    assert saved.source_kind == "official"
    assert saved.extraction_mode == "fixture"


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
    assert client.get(f"/api/patterns/{pattern['id']}").json()["status"] == "needs_recompute"
    assert client.post("/api/discover", json={"mode": "fixture"}).status_code == 200
    assert client.get(f"/api/patterns/{pattern['id']}").json()["status"] == "active"


def test_processing_marks_candidates_for_recalculation_too(tmp_path):
    from baseline.api.server import create_app

    repo = SQLiteRepository(tmp_path / "candidate.sqlite3")
    client = TestClient(create_app(repository=repo))
    assert client.post("/api/demo").status_code == 200
    pattern = repo.list_patterns()[0]
    pattern.status = "candidate"
    repo.save_pattern(pattern)
    document = client.get("/api/documents").json()[0]
    assert client.post("/api/process", json={"document_id": document["id"], "mode": "fixture"}).status_code == 200
    assert client.get(f"/api/patterns/{pattern.id}").json()["status"] == "needs_recompute"
    assert client.post("/api/discover", json={"mode": "fixture"}).status_code == 200
    assert client.get(f"/api/patterns/{pattern.id}").json()["status"] == "active"


def test_partial_processing_failure_returns_saved_results(tmp_path, monkeypatch):
    from baseline.api.server import create_app
    from baseline.domain.models import ExtractionError
    from baseline.extract import FixtureExtractor
    from baseline.services.demo import demo_records

    original = FixtureExtractor.extract

    def extract_with_partial_error(self, document_id, text):
        result = original(self, document_id, text)
        result.errors.append(ExtractionError(segment_index=1, message="处理失败"))
        return result

    monkeypatch.setattr(FixtureExtractor, "extract", extract_with_partial_error)
    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "partial.sqlite3")))
    sample = demo_records()[0]
    document = client.post("/api/documents", json={"title": sample.title, "text": sample.text}).json()
    response = client.post("/api/process", json={"document_id": document["id"], "mode": "fixture"})
    assert response.status_code == 422
    result = response.json()["detail"]
    assert result["document_id"] == document["id"]
    assert result["claim_count"] == 2
    assert result["case_count"] == 1
    assert result["errors"][0]["message"] == "处理失败"
    assert client.get(f"/api/cases/{result['case_ids'][0]}").status_code == 200


def test_case_assembly_failure_does_not_mark_document_processed(tmp_path, monkeypatch):
    import baseline.cases
    from baseline.api.server import create_app
    from baseline.services.demo import demo_records

    def fail_build(repository, document_id):
        raise ValueError("Case 组装失败")

    monkeypatch.setattr(baseline.cases, "build_for_document", fail_build)
    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "build-failed.sqlite3")))
    sample = demo_records()[0]
    document = client.post("/api/documents", json={"title": sample.title, "text": sample.text}).json()
    response = client.post("/api/process", json={"document_id": document["id"], "mode": "fixture"})
    assert response.status_code == 400
    saved = client.get(f"/api/documents/{document['id']}").json()
    assert saved["status"] == "failed"
    assert saved["error"] == "Case 组装失败"
    assert len(client.get("/api/claims", params={"document_id": document["id"]}).json()) == 2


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


def test_document_processing_explains_unbuilt_case_and_subject_feedback_rebuilds_it(tmp_path):
    from baseline.api.server import create_app
    from baseline.cases import build_for_document
    from baseline.domain.models import CaseDraft, ClaimRef
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "subject.sqlite3")
    text = "甲公司有一个团队。他们推出免费工具。"
    doc = repo.save_document(DocumentDTO(title="主体指代", raw_text=text, normalized_text=text,
                                         content_hash="pronoun"))
    quote = "他们推出免费工具。"
    start = text.index(quote)
    claim = ClaimDTO(document_id=doc.id, subject=EntityRef(text="他们"), predicate="推出",
                     event_status="actual",
                     object=EntityRef(text="免费工具"),
                     evidence=Evidence(quote=quote, start=start, end=start + len(quote)))
    draft = CaseDraft(subject_text="甲公司", action="推出免费工具", pattern_text="免费工具获客",
                      claim_refs=[ClaimRef(claim_index=0, role="action")])
    claim_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim],
                                                     case_drafts=[draft]))[0]
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == []
    client = TestClient(create_app(repository=repo))
    report = client.get(f"/api/documents/{doc.id}/processing")
    assert report.status_code == 200
    assert report.json()["case_draft_count"] == 1
    assert report.json()["case_count"] == 0
    issue = report.json()["unbuilt_cases"][0]
    assert issue["draft_id"] == draft.id
    assert issue["claim_ids"] == [claim_id]
    assert "主体" in issue["reason"]
    response = client.post("/api/feedback", json={
        "target_type": "claim", "target_id": claim_id, "operation": "correct_claim",
        "payload": {"changes": {"subject": {"text": "他们", "resolved_name": "甲公司"},
                                  "review_state": "auto"}},
    })
    assert response.status_code == 200, response.text
    updated = client.get(f"/api/documents/{doc.id}/processing").json()
    assert updated["case_count"] == 1
    assert updated["unbuilt_cases"] == []
    case = client.get(f"/api/cases/{updated['case_ids'][0]}").json()
    assert case["subject_name"] == "甲公司"
    saved = repo.get_claim(claim_id)
    assert saved.subject.text == "他们"
    assert saved.subject.resolved_name == "甲公司"
    assert client.get(f"/api/evidence/{claim_id}").json()["quote"] == quote
    # Re-extraction keeps the original mention and replays the human decision.
    from baseline.review import replay_upstream_feedback
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim],
                                          case_drafts=[draft.model_copy(update={"id": "new-draft"})]))
    replay_upstream_feedback(repo)
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == updated["case_ids"]
    assert client.get("/api/documents/missing/processing").status_code == 404


def test_web_source_confirmation_can_promote_a_candidate(tmp_path):
    from baseline.api.server import create_app

    repo = SQLiteRepository(tmp_path / "sources.sqlite3")
    client = TestClient(create_app(repository=repo))
    assert client.post("/api/demo").status_code == 200
    docs = repo.list_documents()
    for doc in docs:
        doc.origin_group_id = None
        repo.update_document(doc)
    assert client.post("/api/discover", json={"mode": "fixture"}).status_code == 200
    assert not any(p["status"] == "active" for p in client.get("/api/patterns").json())
    for index, doc in enumerate(docs):
        response = client.post("/api/feedback", json={
            "target_type": "document", "target_id": doc.id, "operation": "set_origin_group",
            "payload": {"origin_group_id": f"confirmed-{index % 2}"},
        })
        assert response.status_code == 200
    assert client.post("/api/discover", json={"mode": "fixture"}).status_code == 200
    pattern = next(p for p in client.get("/api/patterns").json() if p["status"] == "active")
    assert all(origin.startswith("confirmed-") for case in repo.list_cases()
               for origin in case.source_origin_ids)
    assert all(check["passed"] for check in pattern["promotion_checks"])
    assert pattern["stats"]["distinct_origin_groups"] == 2
