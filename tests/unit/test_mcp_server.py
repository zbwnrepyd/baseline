import sys

import anyio
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from baseline.domain.models import (
    CaseDTO,
    ClaimDTO,
    EntityRef,
    Evidence,
    PatternCaseLink,
    PatternDTO,
)


class QueryFixture:
    def search_baselines(self, query, limit=10, status=None, offset=0):
        if query != "工具" or limit != 3 or status != "active" or offset:
            return []
        return [self.get_baseline("pattern-1")]

    def get_baseline(self, pattern_id):
        if pattern_id != "pattern-1":
            raise ValueError(f"Pattern not found: {pattern_id}")
        return PatternDTO(
            id=pattern_id,
            name="免费工具",
            summary="以工具触达用户",
            mechanism="发现需求",
            status="active",
            case_links=[PatternCaseLink(case_id="case-1")],
        )

    def search_cases(self, query, limit=10, entity_id=None, offset=0):
        if query != "工具" or limit != 4 or entity_id != "entity-1" or offset:
            return []
        return [
            CaseDTO(
                id="case-1",
                primary_entity_id=entity_id,
                action="推出免费工具",
                action_claim_ids=["claim-1"],
            )
        ]

    def get_case(self, case_id):
        if case_id != "case-1":
            raise ValueError("Case not found")
        return CaseDTO(
            id=case_id,
            primary_entity_id="entity-1",
            action="推出免费工具",
            action_claim_ids=["claim-1"],
        )

    def get_evidence(self, claim_id):
        if claim_id != "claim-1":
            raise ValueError(f"Claim not found: {claim_id}")
        return {
            "claim_id": claim_id,
            "claim": ClaimDTO(
                id=claim_id,
                document_id="document-1",
                subject=EntityRef(text="他们"),
                predicate="推出",
                object=EntityRef(text="免费工具"),
                evidence=Evidence(quote="推出免费工具", start=0, end=6),
            ).model_dump(mode="json"),
            "document_id": "document-1",
            "title": "示例",
            "source_url": "https://example.org/article",
            "source_kind": "unknown",
            "source_reliability": None,
            "published_at": None,
            "quote": "推出免费工具",
            "start": 0,
            "end": 6,
            "context": "推出免费工具",
            "review_state": "auto",
        }


def test_tool_schemas_describe_results_and_partial_errors():
    from baseline.mcp_server import create_server
    from baseline.services.commands import CommandService

    server = create_server(QueryFixture(), CommandService(None))
    tools = {tool.name: tool for tool in anyio.run(server.list_tools)}
    expected = {
        "search_baselines": {"results"},
        "get_baseline": {"id", "case_links", "cases"},
        "search_cases": {"results"},
        "get_evidence": {"claim_id", "document_id", "quote", "claim"},
        "get_document": {"document", "claims", "processing", "ui_path"},
        "list_documents": {"results", "total", "limit", "offset"},
        "get_case": {"id", "action", "action_claim_ids"},
        "get_evidence_batch": {"results", "errors"},
        "import_and_process_document": {
            "mode", "document_id", "document", "processing", "case_ids", "errors", "error",
            "ui_path",
        },
        "discover_patterns": {"mode", "pattern_ids", "pattern_count"},
    }
    for name, fields in expected.items():
        assert fields <= tools[name].output_schema.get("properties", {}).keys(), name
    definitions = tools["import_and_process_document"].output_schema["$defs"]
    assert {"mode", "errors", "case_ids", "patterns_need_recompute"} <= definitions[
        "ProcessingResult"
    ]["properties"].keys()
    assert {"document_id", "subject", "evidence"} <= tools["get_evidence"].output_schema[
        "$defs"
    ]["ClaimDTO"]["properties"].keys()
    for name in ("search_baselines", "search_cases"):
        limit = tools[name].input_schema["properties"]["limit"]
        assert limit["minimum"] == 1 and limit["maximum"] == 100
    assert "isError" in tools["import_and_process_document"].description
    assert "errors" in tools["get_evidence_batch"].description


def test_stdio_tools_return_serializable_results_and_evidence():
    from baseline.mcp_server import create_server

    assert create_server(QueryFixture()) is not None

    async def exercise_client():
        params = StdioServerParameters(command=sys.executable, args=[__file__, "--server"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            tools = await client.list_tools()
            assert {tool.name for tool in tools.tools} == {
                "search_baselines",
                "get_baseline",
                "search_cases",
                "get_evidence",
                "get_document",
                "list_documents",
                "get_case",
                "get_evidence_batch",
            }

            patterns = await client.call_tool(
                "search_baselines", {"query": "工具", "limit": 2, "status": "active"}
            )
            assert patterns.structured_content["results"][0]["id"] == "pattern-1"
            pattern = await client.call_tool("get_baseline", {"pattern_id": "pattern-1"})
            assert pattern.structured_content["case_links"][0]["case_id"] == "case-1"
            assert pattern.structured_content["cases"][0]["action_claim_ids"] == ["claim-1"]
            cases = await client.call_tool(
                "search_cases", {"query": "工具", "limit": 3, "entity_id": "entity-1"}
            )
            assert cases.structured_content["results"][0]["action_claim_ids"] == ["claim-1"]
            evidence = await client.call_tool("get_evidence", {"claim_id": "claim-1"})
            assert evidence.structured_content["document_id"] == "document-1"
            assert evidence.structured_content["source_url"] == "https://example.org/article"
            assert evidence.structured_content["quote"] == "推出免费工具"
            assert evidence.structured_content["claim"]["subject"]["text"] == "他们"

            missing = await client.call_tool("get_evidence", {"claim_id": "missing"})
            assert missing.is_error
            assert "Claim not found: missing" in missing.content[0].text

    anyio.run(exercise_client)


if __name__ == "__main__" and "--server" in sys.argv:
    from baseline.mcp_server import create_server

    create_server(QueryFixture()).run()


def test_stdio_real_services_import_process_read_and_discover(tmp_path):
    from baseline.services.demo import demo_records

    async def exercise_client():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", "from baseline.cli import main; main(['serve-mcp'])"],
            env={"BASELINE_DB_PATH": str(tmp_path / "mcp.sqlite3")},
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            for record in demo_records():
                imported = await client.call_tool("import_and_process_document", {
                    "title": record.title, "text": record.text,
                    "source_url": record.source_url, "mode": "fixture",
                })
                assert not imported.is_error, imported.content
                result = imported.structured_content
                assert result["mode"] == "fixture"
                assert result["document_id"] == result["document"]["id"]
                assert result["case_ids"] == result["processing"]["case_ids"]
                assert result["errors"] == []
                assert result["processing"]["claim_count"] == 2
                assert result["processing"]["case_count"] == 1
                assert result["processing"]["mode"] == "fixture"
                assert result["processing"]["errors"] == []
                document_id = result["document"]["id"]
                assert result["ui_path"] == f"/?view=documents&document={document_id}"
                document = await client.call_tool("get_document", {"document_id": document_id})
                assert document.structured_content["ui_path"] == result["ui_path"]
                assert document.structured_content["document"]["normalized_text"] == record.text
                claims = document.structured_content["claims"]
                assert len(claims) == 2
                assert document.structured_content["processing"]["case_ids"]
                case = await client.call_tool("get_case", {
                    "case_id": result["processing"]["case_ids"][0],
                })
                ids = case.structured_content["action_claim_ids"]
                assert ids
                evidence = await client.call_tool("get_evidence_batch", {"claim_ids": ids})
                assert evidence.structured_content["results"][0]["quote"] in record.text
                assert evidence.structured_content["results"][0]["source_url"] == record.source_url
                partial = await client.call_tool("get_evidence_batch", {
                    "claim_ids": [ids[0], "missing"],
                })
                assert len(partial.structured_content["results"]) == 1
                assert partial.structured_content["errors"][0]["claim_id"] == "missing"
            failed = await client.call_tool("import_and_process_document", {
                "title": "Unknown fixture", "text": "Unsupported sample", "mode": "fixture",
            })
            assert not failed.is_error
            assert failed.structured_content["document"]["status"] == "failed"
            assert "no fixture output" in failed.structured_content["error"]
            assert failed.structured_content["processing"]["claim_count"] == 0
            assert failed.structured_content["document_id"] == failed.structured_content["document"]["id"]
            assert failed.structured_content["case_ids"] == []
            assert "no fixture output" in failed.structured_content["errors"][0]["message"]
            discovered = await client.call_tool("discover_patterns", {"mode": "fixture"})
            assert not discovered.is_error, discovered.content
            assert discovered.structured_content["mode"] == "fixture"
            assert discovered.structured_content["pattern_ids"]
            patterns = await client.call_tool("search_baselines", {"query": ""})
            assert patterns.structured_content["results"]

    anyio.run(exercise_client)
