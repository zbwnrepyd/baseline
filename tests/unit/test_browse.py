import sqlite3
from datetime import UTC, datetime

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
from baseline.store import sqlite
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


def test_entity_filters_combine_before_pagination_and_exclude_nonmembers(tmp_path):
    from baseline.domain.models import EntityDTO, PatternCaseLink

    repo = SQLiteRepository(tmp_path / "db.sqlite")
    client = TestClient(create_app(repository=repo))
    actors = [EntityDTO(name="同名主体", canonical_key=f"actor-{i}", kind="company") for i in range(2)]
    for actor in actors:
        repo.save_entity(actor)
    for index in range(3):
        doc = client.post("/api/documents", json={"text": f"第{index}篇甲推出工具。"}).json()
        actor = actors[index % 2]
        claim = ClaimDTO(document_id=doc["id"], subject=EntityRef(text="甲", entity_id=actor.id),
                         predicate="推出", object=EntityRef(text="工具"), event_status="actual",
                         evidence=Evidence(quote=doc["normalized_text"], start=0, end=len(doc["normalized_text"])))
        claim_id = repo.save_extraction(ExtractionResult(document_id=doc["id"], claims=[claim]))[0]
        case = CaseDTO(primary_entity_id=actor.id, subject_name=actor.name, action="推出工具",
                       action_claim_ids=[claim_id])
        repo.save_case(case)
        if index == 0:
            included = PatternDTO(name="有效", summary="概述", mechanism="解释",
                                  case_links=[PatternCaseLink(case_id=case.id)])
            excluded = PatternDTO(name="排除", summary="概述", mechanism="解释",
                                  case_links=[PatternCaseLink(case_id=case.id, membership="excluded")])
            repo.save_pattern(included)
            repo.save_pattern(excluded)
    first = client.get("/api/library/claims", params={"entity_id": actors[0].id, "event_status": "actual", "limit": 1}).json()
    second = client.get("/api/library/claims", params={"entity_id": actors[0].id, "event_status": "actual", "limit": 1, "offset": 1}).json()
    assert first["total"] == second["total"] == 2
    assert first["has_more"] and not second["has_more"]
    assert first["items"][0]["id"] != second["items"][0]["id"]
    assert client.get("/api/library/cases", params={"entity_id": actors[1].id}).json()["total"] == 1
    patterns = client.get("/api/library/patterns", params={"entity_id": actors[0].id}).json()
    assert [p["id"] for p in patterns["items"]] == [included.id]
    assert client.get("/api/library/documents", params={"entity_id": actors[0].id}).status_code == 400
    assert client.get("/api/library/cases", params={"event_status": "actual"}).status_code == 400
    assert client.get("/api/library/claims", params={"review_state": "needs_review"}).json()["total"] == 0
    assert client.get("/api/library/documents", params={"source_kind": "url"}).json()["total"] == 0


def test_entity_options_search_aliases_paginate_and_restore_selection(tmp_path):
    from baseline.domain.models import EntityAliasDTO, EntityDTO

    repo = SQLiteRepository(tmp_path / "db.sqlite")
    actor = EntityDTO(name="京东", canonical_key="京东", kind="company")
    repo.save_entity(actor)
    repo.save_entity_alias(EntityAliasDTO(entity_id=actor.id, alias="JD", normalized_alias="jd"))
    client = TestClient(create_app(repository=repo))
    page = client.get("/api/entities", params={"query": "jd", "limit": 1}).json()
    assert page["items"] == [{"id": actor.id, "name": "京东", "kind": "company"}]
    assert page["total"] == 1 and not page["has_more"]
    assert client.get("/api/entities", params={"entity_id": actor.id}).json()["items"] == page["items"]
    assert client.get("/api/entities", params={"query": "jd", "offset": 1}).json()["items"] == []


def test_entity_page_uses_one_read_snapshot_during_import(tmp_path, monkeypatch):
    from contextlib import contextmanager

    from baseline.domain.models import EntityDTO

    repo = SQLiteRepository(tmp_path / "db.sqlite")
    original = repo._session
    inserted = False

    def on_query(sql):
        nonlocal inserted
        if sql.startswith("SELECT e.id,") and not inserted:
            inserted = True
            repo.save_entity(EntityDTO(name="刚导入", canonical_key="new"))

    @contextmanager
    def traced_session():
        with original() as db:
            db.set_trace_callback(on_query)
            yield db

    monkeypatch.setattr(repo, "_session", traced_session)
    page = repo.browse_entities("", 20, 0)
    assert inserted
    assert page.total == 0 and page.items == []


def test_browse_rejects_offset_outside_sqlite_integer_range(tmp_path):
    client = TestClient(create_app(repository=SQLiteRepository(tmp_path / "db.sqlite")))
    for route in ("/api/entities", "/api/library/claims"):
        assert client.get(route, params={"offset": 9223372036854775808}).status_code == 422


def test_unmarked_event_status_matches_null_and_missing_but_not_uncertain(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    client = TestClient(create_app(repository=repo))
    document = client.post('/api/documents', json={'text': '甲上线工具。甲拟上线工具。'}).json()
    claims = [ClaimDTO(document_id=document['id'], subject=EntityRef(text='甲'), predicate='上线',
                       object=EntityRef(text=f'工具{i}'), event_status=status,
                       evidence=Evidence(quote='甲上线工具。', start=0, end=6))
              for i, status in enumerate((None, None, 'uncertain', 'actual'))]
    ids = repo.save_extraction(ExtractionResult(document_id=document['id'], claims=claims))
    with repo._session() as db:
        db.execute("UPDATE claims SET payload=json_remove(payload,'$.event_status') WHERE id=?", (ids[1],))
    result = client.get('/api/library/claims', params={'event_status': 'unmarked', 'document_id': document['id'], 'limit': 1}).json()
    assert result['total'] == 2 and result['has_more']
    second = client.get('/api/library/claims', params={'event_status': 'unmarked', 'offset': 1}).json()
    assert second['items'][0]['id'] != result['items'][0]['id']
    assert client.get('/api/library/claims', params={'event_status': 'uncertain'}).json()['total'] == 1


def test_document_day_directory_counts_before_paging_and_uses_shanghai_date(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    client = TestClient(create_app(repository=repo))
    for index in range(23):
        doc = client.post('/api/documents', json={'text': f'目录资料 {index}'}).json()
        stored = repo.get_document(doc['id'])
        stored.ingested_at = datetime.fromisoformat('2026-11-15T16:05:00+00:00' if index < 22 else '2026-11-15T15:55:00+00:00')
        stored.status = 'processed' if index < 21 else 'pending'
        repo.update_document(stored)
    directory = client.get('/api/document-days', params={'limit': 1}).json()
    assert directory['document_total'] == 23
    assert directory['total'] == 2 and directory['has_more']
    assert directory['items'] == [{'day': '2026-11-16', 'document_count': 22}]
    assert client.get('/api/document-days', params={'status': ''}).json()['document_total'] == 23
    page = client.get('/api/library/documents', params={'collection_day': '2026-11-16', 'offset': 20}).json()
    assert page['total'] == 22 and len(page['items']) == 2 and not page['has_more']
    filtered = client.get('/api/document-days', params={'status': 'processed', 'query': '目录资料'}).json()
    assert filtered['document_total'] == 21
    assert filtered['items'] == [{'day': '2026-11-16', 'document_count': 21}]
    assert client.get('/api/library/claims', params={'collection_day': '2026-11-16'}).status_code == 400
    assert client.get('/api/library/documents', params={'collection_day': 'wrong'}).status_code == 422


def test_claim_and_case_summaries_return_direct_action_sources(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    client = TestClient(create_app(repository=repo))
    doc = client.post('/api/documents', json={'text': '甲发布工具。甲认为行业增长。'}).json()
    claims = [ClaimDTO(document_id=doc['id'], subject=EntityRef(text='甲'), predicate='发布',
                       object=EntityRef(text='工具'), evidence=Evidence(quote='甲发布工具。')),
              ClaimDTO(document_id=doc['id'], subject=EntityRef(text='甲'), predicate='认为',
                       object=EntityRef(text='行业增长'), evidence=Evidence(quote='甲认为行业增长。'))]
    ids = repo.save_extraction(ExtractionResult(document_id=doc['id'], claims=claims))
    other = client.post('/api/documents', json={'text': '只有背景。'}).json()
    context = repo.save_extraction(ExtractionResult(document_id=other['id'], claims=[
        ClaimDTO(document_id=other['id'], subject=EntityRef(text='甲'), predicate='背景',
                 object=EntityRef(text='信息'), evidence=Evidence(quote='只有背景。'))]))[0]
    case = CaseDTO(primary_entity_id='actor', subject_name='甲', action='发布工具',
                   action_claim_ids=ids, context_claim_ids=[context])
    repo.save_case(case)
    claim = client.get('/api/library/claims').json()['items'][0]
    assert claim['document_ingested_at'] == doc['ingested_at']
    summary = client.get('/api/library/cases').json()['items'][0]
    assert summary['primary_entity_id'] == 'actor'
    assert len(summary['sources']) == 1
    assert summary['sources'][0]['document_id'] == doc['id']
    assert summary['sources'][0]['document_title'] == doc['title']
    assert summary['sources'][0]['claim_id'] in ids


def test_case_added_day_filters_first_save_before_pagination(tmp_path, monkeypatch):
    repo = SQLiteRepository(tmp_path / "db.sqlite")
    client = TestClient(create_app(repository=repo))
    cases = [
        ("before-midnight", "2026-11-17T15:59:59.999999"),
        ("at-midnight", "2026-11-17T16:00:00"),
        ("after-midnight", "2026-11-17T17:00:00"),
    ]
    for case_id, time in cases:
        added = datetime.fromisoformat(time).replace(tzinfo=UTC)
        monkeypatch.setattr(sqlite, "utc_now", lambda added=added: added)
        repo.save_case(CaseDTO(id=case_id, primary_entity_id="actor", action="发布工具"))
    repo.save_case(CaseDTO(id="at-midnight", primary_entity_id="actor", action="发布新工具"))

    url = "/api/library/cases"
    filters = {"added_day": "2026-11-18", "entity_id": "actor", "query": "发布", "limit": 1}
    page = client.get(url, params=filters).json()
    assert page["total"] == 2 and page["has_more"]
    assert page["items"][0]["id"] == "after-midnight"
    second = client.get(url, params={**filters, "offset": 1}).json()["items"][0]
    assert second["id"] == "at-midnight"
    assert second["added_at"] == "2026-11-17T16:00:00Z"
    previous = client.get(url, params={"added_day": "2026-11-17"}).json()
    assert [item["id"] for item in previous["items"]] == ["before-midnight"]
    directory = client.get("/api/case-days", params={"limit": 1}).json()
    assert directory["case_total"] == 3 and directory["total"] == 2 and directory["has_more"]
    assert directory["items"] == [{"day": "2026-11-18", "case_count": 2}]
    oldest = client.get("/api/case-days", params={"sort": "oldest"}).json()
    assert [item["day"] for item in oldest["items"]] == ["2026-11-17", "2026-11-18"]
    matching = client.get("/api/case-days", params={"query": "新工具"}).json()
    assert matching["items"] == [{"day": "2026-11-18", "case_count": 1}]
    assert client.get("/api/library/claims", params={"added_day": "2026-11-18"}).status_code == 400
    assert client.get(url, params={"added_day": "wrong"}).status_code == 422


def test_case_added_day_keeps_historical_cases_browsable(tmp_path):
    path = tmp_path / "db.sqlite"
    case = CaseDTO(id="old", primary_entity_id="actor", action="发布工具")
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE cases (id TEXT PRIMARY KEY, primary_entity_id TEXT NOT NULL, payload TEXT NOT NULL)")
        db.execute("INSERT INTO cases VALUES (?, ?, ?)", (case.id, case.primary_entity_id, case.model_dump_json()))

    repo = SQLiteRepository(path)
    repo.save_case(case)
    client = TestClient(create_app(repository=SQLiteRepository(path)))
    assert client.get("/api/library/cases").json()["items"][0]["added_at"] is None
    assert client.get("/api/library/cases", params={"added_day": "2026-11-18"}).json()["total"] == 0
    assert client.get("/api/case-days").json()["items"] == [{"day": None, "case_count": 1}]
    undated = client.get("/api/library/cases", params={"added_day": "undated"}).json()
    assert [item["id"] for item in undated["items"]] == ["old"]
