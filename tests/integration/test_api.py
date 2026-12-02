import httpx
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


def test_arbitrary_material_imports_cited_pages_without_report_format(tmp_path, monkeypatch):
    from baseline.api.server import create_app

    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    url = "https://news.example/notes"
    html = _source_page("原报道", url, "原文说公司推出了这项产品。")
    monkeypatch.setattr(httpx, "get", lambda url, **_: httpx.Response(
        200, text=html, request=httpx.Request("GET", url),
    ))
    repo = SQLiteRepository(tmp_path / "brief.sqlite3")
    client = TestClient(create_app(repository=repo))
    response = client.post("/api/documents", json={
        "text": f"产品 brief\n先记两个想法。相关报道见 [原网页]({url})。", "resolve_sources": True,
    })

    item, = response.json()["items"]
    assert item["source_url"] == url and item["error"] is None
    assert repo.get_document(item["document_id"]).raw_text.startswith("原报道")
    assert len(repo.list_documents()) == 1


def test_unlinked_transcript_searches_then_imports_only_quoted_match(tmp_path, monkeypatch):
    import json

    from baseline.api.server import create_app

    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "fixture")
    monkeypatch.setenv("MODEL_BASE_URL", "https://model.example")
    monkeypatch.setenv("MODEL_NAME", "fixture")
    good = "https://news.example/original"
    wrong = "https://news.example/other"
    quote = "Acme released an invoicing API in September."

    def get(url, **kwargs):
        request = httpx.Request("GET", url)
        if url == "https://api.search.brave.com/res/v1/web/search":
            assert kwargs["params"]["q"] == "Acme invoicing API September"
            return httpx.Response(200, request=request, json={"web": {"results": [
                {"url": wrong}, {"url": good},
            ]}})
        html = _source_page("新闻", url, quote if url == good else "An unrelated article about a game.")
        return httpx.Response(200, text=html, request=request)

    replies = iter([
        {"leads": [{"question": "Acme 是否上线账单 API？", "query": "Acme invoicing API September", "terms": ["Acme", "invoicing"]}]},
        {"matches": [{"candidate": 0, "quote": "invented quote", "relation": "support"},
                     {"candidate": 1, "quote": quote, "relation": "support"}]},
    ])
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", lambda url, **_: httpx.Response(
        200, request=httpx.Request("POST", url), json={"choices": [
            {"message": {"content": json.dumps(next(replies))}},
        ]},
    ))
    repo = SQLiteRepository(tmp_path / "transcript.sqlite3")
    response = TestClient(create_app(repository=repo)).post("/api/documents", json={
        "text": "语音转文字：嗯，Acme 好像九月份发布了收费账单 API，查一下。", "resolve_sources": True,
    })
    item, = response.json()["items"]
    assert item["source_url"] == good and item["quote"] == quote
    assert len(repo.list_documents()) == 1


def test_unresolved_input_is_reported_without_saving_a_summary(tmp_path, monkeypatch):
    from baseline.api.server import create_app

    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    repo = SQLiteRepository(tmp_path / "unresolved.sqlite3")
    response = TestClient(create_app(repository=repo)).post("/api/documents", json={
        "text": "我的新想法：把单人团队的手工任务合并起来。", "resolve_sources": True,
    })
    item, = response.json()["items"]
    assert item["document_id"] is None and item["error"]
    assert repo.list_documents() == []


def test_pdf_upload_resolves_clickable_references_without_text_pasting(tmp_path, monkeypatch):
    from base64 import b64encode
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.annotations import Link

    from baseline.api.server import create_app

    url = "https://news.example/pdf-reference"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_annotation(0, Link(rect=(0, 0, 80, 30), url=url))
    output = BytesIO()
    writer.write(output)
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    monkeypatch.setattr(httpx, "get", lambda url, **_: httpx.Response(
        200, text=_source_page("PDF 引用的原报道", url, "这段原文来自报告中的引用。"),
        request=httpx.Request("GET", url),
    ))
    repo = SQLiteRepository(tmp_path / "pdf.sqlite3")
    response = TestClient(create_app(repository=repo)).post("/api/documents", json={
        "title": "产品研究.pdf", "pdf_base64": b64encode(output.getvalue()).decode(),
        "resolve_sources": True,
    })
    assert response.status_code == 201, response.text
    item, = response.json()["items"]
    assert item["source_url"] == url and item["error"] is None
    assert "这段原文来自报告中的引用" in repo.get_document(item["document_id"]).raw_text


def test_api_imports_daily_sources_with_partial_results_and_stable_ids(tmp_path, monkeypatch):
    from baseline.api.server import create_app
    from baseline.ingest import import_text
    from baseline.ingest.sources import fetch_article

    first_url = "https://www.founderland.ai/articles/light-anchor-launches-abc"
    second_url = "https://news.example/second"
    pages = {
        "https://www.founderland.ai/sitemap.xml": (
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"<url><loc>{first_url}</loc><lastmod>2026-11-27</lastmod></url></urlset>"
        ),
        first_url: _source_page(
            "Light Anchor opens a brand", first_url, "Light Anchor began shipping products.",
        ),
        second_url: _source_page(
            "第二家公司公告", second_url, "第二家公司向现有客户推出了新的产品。",
        ),
    }

    def fetch(url, **kwargs):
        clean_url = str(url).split("?", 1)[0]
        return httpx.Response(200, text=pages[clean_url], request=httpx.Request("GET", str(url)))

    monkeypatch.setattr("baseline.ingest.sources.httpx.get", fetch)
    repo = SQLiteRepository(tmp_path / "daily.sqlite3")
    earlier_text = f"November 27, 2026\n\n{fetch_article(first_url).text}"
    legacy = import_text(repo, "早期导入", earlier_text, first_url.replace("www.", ""))
    repo.update_document(legacy.model_copy(update={"published_at": "2026-11-27"}))
    annotated = f"这是我的摘要。\n\n{fetch_article(second_url).text}"
    summary = import_text(repo, "手工附注", annotated, second_url)
    client = TestClient(create_app(repository=repo))
    body = {"resolve_sources": True, "text": f"""
# 全球初创公司关键商业决策日报｜2026-11-28
### **01｜Light Anchor：经营消费品牌**
来源：Founderland，2026-11-27。
### **02｜第二家公司：推出产品**
来源：[原始报道]({second_url}?utm_source=daily)，2026-11-27。
### **03｜第三家公司：扩大范围**
来源：尚无索引的媒体，2026-11-27。
"""}
    response = client.post("/api/documents", json=body)
    assert response.status_code == 201, response.text
    first, second, missing = response.json()["items"]
    assert first["document_id"] == legacy.id
    assert repo.get_document(first["document_id"]).raw_text == legacy.raw_text
    assert second["document_id"] != summary.id
    assert second["status"] == "pending"
    assert second["source_url"] == second_url
    assert missing["document_id"] is None and missing["error"]
    document = client.get(f"/api/documents/{second['document_id']}").json()
    assert document["published_at"] == "2026-11-27"
    assert "第二家公司向现有客户推出了新的产品。" in document["raw_text"]
    assert document["title"] == "第二家公司公告"
    assert client.post("/api/documents", json=body).json() == response.json()
    assert len(repo.list_documents()) == 3


def _source_page(title, url, paragraph):
    return (
        f'<html><head><title>{title}</title><link rel="canonical" href="{url}">'
        '<meta property="article:published_time" content="2026-11-27T08:00:00Z"></head>'
        f"<body><article><h1>{title}</h1><p>{paragraph * 12}</p></article></body></html>"
    )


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
