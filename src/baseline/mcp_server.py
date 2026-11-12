from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import TypeAdapter

from baseline.domain.ports import QueryService


def create_server(service: QueryService) -> MCPServer:
    """Create a read-only MCP server backed by the supplied query service."""
    server = MCPServer("Baseline")
    read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)

    @server.tool(annotations=read_only)
    def search_baselines(query: str, limit: int = 10, status: str | None = None) -> dict[str, Any]:
        """Search patterns and baselines, optionally filtering by status."""
        return {
            "results": [
                pattern.model_dump(mode="json")
                for pattern in service.search_baselines(query, limit=limit, status=status)
            ]
        }

    @server.tool(annotations=read_only)
    def get_baseline(pattern_id: str) -> dict[str, Any]:
        """Get a pattern, linked cases, and their source claim IDs."""
        try:
            pattern = service.get_baseline(pattern_id)
            result = pattern.model_dump(mode="json")
            result["cases"] = [
                service.get_case(link.case_id).model_dump(mode="json")
                for link in pattern.case_links
            ]
            return result
        except (ValueError, LookupError) as exc:
            raise ToolError(str(exc)) from exc

    @server.tool(annotations=read_only)
    def search_cases(query: str, entity_id: str | None = None, limit: int = 10) -> dict[str, Any]:
        """Search cases, optionally filtering by primary entity."""
        return {
            "results": [
                case.model_dump(mode="json")
                for case in service.search_cases(query, limit=limit, entity_id=entity_id)
            ]
        }

    @server.tool(annotations=read_only)
    def get_evidence(claim_id: str) -> dict[str, Any]:
        """Get a claim's source document and quoted evidence."""
        try:
            evidence = service.get_evidence(claim_id)
        except (ValueError, LookupError) as exc:
            raise ToolError(str(exc)) from exc
        return TypeAdapter(dict[str, Any]).dump_python(evidence, mode="json")

    return server
