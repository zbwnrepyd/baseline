import os
import sys

import anyio
import httpx
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from baseline.api.server import create_app
from baseline.domain.models import ExtractionError, ExtractionResult
from baseline.mcp_server import create_server
from baseline.services.commands import CommandService
from baseline.services.demo import demo_records
from baseline.services.query import QueryService
from baseline.store.sqlite import SQLiteRepository


def test_agent_input_and_http_read_the_same_artifacts(tmp_path):
    database = tmp_path / "shared.sqlite3"
    http = TestClient(create_app(repository=SQLiteRepository(database)))

    async def exercise():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", "from baseline.cli import main; raise SystemExit(main())", "serve-mcp"],
            env={**os.environ, "BASELINE_DB_PATH": str(database)},
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            documents = []
            for sample in demo_records():
                result = await client.call_tool("import_and_process_document", {
                    "mode": "fixture", "title": sample.title, "text": sample.text,
                    "source_url": sample.source_url,
                })
                assert not result.is_error, result.content
                data = result.structured_content
                assert not data["errors"]
                documents.append(data["document_id"])
                assert data["ui_path"] == f"/?view=documents&document={data['document_id']}"
                stored_document = http.get(f"/api/documents/{data['document_id']}").json()
                assert stored_document["source_kind"] == "url"
                assert stored_document["extraction_mode"] == "fixture"
                assert len(data["case_ids"]) == 1
                report = http.get(f"/api/documents/{data['document_id']}/processing").json()
                assert report["case_ids"] == data["case_ids"]
                assert report["claim_count"] == 2
                response = http.post("/api/feedback", json={
                    "target_type": "document", "target_id": data["document_id"],
                    "operation": "set_origin_group",
                    "payload": {"origin_group_id": sample.origin_group_id},
                })
                assert response.status_code == 200

            listed = await client.call_tool("list_documents", {"limit": 2, "offset": 0})
            assert not listed.is_error, listed.content
            assert listed.structured_content["total"] == 4
            assert len(listed.structured_content["results"]) == 2
            assert listed.structured_content["results"][0]["id"] in documents
            assert "raw_text" not in listed.structured_content["results"][0]
            assert listed.structured_content["results"][0]["extraction_mode"] == "fixture"
            first_cases = await client.call_tool("search_cases", {"query": "", "limit": 2})
            second_cases = await client.call_tool("search_cases", {"query": "", "limit": 2, "offset": 2})
            assert first_cases.structured_content["has_more"] is True
            assert second_cases.structured_content["has_more"] is False
            assert len(second_cases.structured_content["results"]) == 2
            assert {item["id"] for item in first_cases.structured_content["results"]}.isdisjoint(
                {item["id"] for item in second_cases.structured_content["results"]}
            )

            discovery = await client.call_tool("discover_patterns", {"mode": "fixture"})
            assert not discovery.is_error, discovery.content
            assert discovery.structured_content["scope"] == "all"
            pattern_id = discovery.structured_content["pattern_ids"][0]
            pattern = http.get(f"/api/patterns/{pattern_id}").json()
            assert pattern["status"] == "active"
            case_id = pattern["case_links"][0]["case_id"]
            case = http.get(f"/api/cases/{case_id}").json()
            claim_id = case["action_claim_ids"][0]
            evidence = await client.call_tool("get_evidence_batch", {"claim_ids": [claim_id]})
            assert not evidence.is_error, evidence.content
            from_agent = evidence.structured_content["results"][0]
            from_http = http.get(f"/api/evidence/{claim_id}").json()
            assert from_agent == from_http
            assert from_agent["document_id"] in documents
            assert from_agent["claim"]["evidence"]["quote"] == from_agent["quote"]
            assert from_agent["source_url"]
            partial = await client.call_tool("get_evidence_batch", {"claim_ids": [claim_id, "missing"]})
            assert partial.structured_content == http.post(
                "/api/evidence/batch", json={"claim_ids": [claim_id, "missing"]}
            ).json()
            sample = demo_records()[0]
            repeated = await client.call_tool("import_and_process_document", {
                "mode": "fixture", "title": sample.title, "text": sample.text,
            })
            assert repeated.structured_content["processing"]["patterns_need_recompute"] is True
            assert http.get(f"/api/patterns/{pattern_id}").json()["status"] == "needs_recompute"

    anyio.run(exercise)


def test_mcp_daily_uses_existing_import_tool_and_processes_available_source(tmp_path, monkeypatch):
    html = (
        '<html><head><title>公司甲的公告</title>'
        '<meta property="article:published_time" content="2026-11-27"></head>'
        '<body><article><h1>公司甲的公告</h1><p>'
        + "公司甲把软件上线给现有客户。" * 20
        + "</p></article></body></html>"
    )
    monkeypatch.setattr("baseline.ingest.sources.httpx.get", lambda url, **kwargs: httpx.Response(
        200, text=html, request=httpx.Request("GET", url),
    ))
    monkeypatch.setenv("MODEL_BASE_URL", "https://model.example")
    monkeypatch.setenv("MODEL_NAME", "test-model")
    monkeypatch.setattr(
        "baseline.extract.provider.CompatibleExtractor.extract",
        lambda self, document_id, text: ExtractionResult(document_id=document_id),
    )
    repo = SQLiteRepository(tmp_path / "daily-mcp.sqlite3")
    server = create_server(QueryService(repo), CommandService(repo))

    async def exercise():
        result = await server.call_tool("import_and_process_document", {
            "mode": "live",
            "resolve_sources": True,
            "text": """
# 初创公司关键决策日报
### 01｜公司甲：软件上线
来源：[公司公告](https://news.example/first)，2026-11-27。
### 02｜公司乙：扩大市场
来源：未知媒体，2026-11-27。
""",
        })
        assert not result.is_error
        success, missing = result.structured_content["items"]
        assert success["status"] == "processed"
        assert success["processing"]["mode"] == "live"
        assert success["ui_path"].endswith(success["document_id"])
        assert missing["document_id"] is None and missing["error"]
        assert result.structured_content["errors"]
        assert len(repo.list_documents()) == 1

    anyio.run(exercise)


def test_mcp_daily_processes_a_repeated_failed_document_once(tmp_path, monkeypatch):
    html = (
        "<html><head><title>原始报道</title></head><body><article><h1>原始报道</h1><p>"
        + "这是一篇可读取的原始报道。" * 20
        + "</p></article></body></html>"
    )
    monkeypatch.setattr("baseline.ingest.sources.httpx.get", lambda url, **kwargs: httpx.Response(
        200, text=html, request=httpx.Request("GET", url),
    ))
    monkeypatch.setenv("MODEL_BASE_URL", "https://model.example")
    monkeypatch.setenv("MODEL_NAME", "test-model")
    calls = []

    def extract(self, document_id, text):
        calls.append(document_id)
        return ExtractionResult(document_id=document_id, errors=[
            ExtractionError(segment_index=0, message="模型返回错误"),
        ])

    monkeypatch.setattr("baseline.extract.provider.CompatibleExtractor.extract", extract)
    repo = SQLiteRepository(tmp_path / "daily-mcp.sqlite3")
    server = create_server(QueryService(repo), CommandService(repo))

    async def exercise():
        result = await server.call_tool("import_and_process_document", {
            "mode": "live", "resolve_sources": True, "text": """
01｜第一条
来源：https://news.example/first
02｜重复引用
来源：https://news.example/first
""",
        })
        first, second = result.structured_content["items"]
        assert first["status"] == second["status"] == "failed"
        assert calls == [first["document_id"]]
        assert first["document_id"] == second["document_id"]

    anyio.run(exercise)
