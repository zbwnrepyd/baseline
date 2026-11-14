from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import TypeAdapter

from baseline.domain.ports import QueryService
from baseline.services.commands import CommandService


def create_server(service: QueryService, commands: CommandService | None = None) -> MCPServer:
    """Create an MCP server backed by the supplied services."""
    server = MCPServer("Baseline")
    read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)

    @server.tool(annotations=read_only)
    def search_baselines(query: str, limit: int = 10, status: str | None = None) -> dict[str, Any]:
        """Search patterns and baselines, optionally filtering by status.

        A needs_recompute status means the pattern awaits a new discovery run.
        """
        return {
            "results": [
                pattern.model_dump(mode="json")
                for pattern in service.search_baselines(query, limit=limit, status=status)
            ]
        }

    @server.tool(annotations=read_only)
    def get_baseline(pattern_id: str) -> dict[str, Any]:
        """Get a pattern, linked cases, and their source claim IDs.

        A needs_recompute status means the pattern awaits a new discovery run.
        """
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

    @server.tool(annotations=read_only)
    def get_document(document_id: str) -> dict[str, Any]:
        """Read a document, its claims, and the current processing report."""
        try:
            return {
                "document": service.get_document(document_id).model_dump(mode="json"),
                "claims": [claim.model_dump(mode="json") for claim in service.list_claims(document_id)],
                "processing": service.get_document_processing(document_id).model_dump(mode="json"),
            }
        except (ValueError, LookupError) as exc:
            raise ToolError(str(exc)) from exc

    @server.tool(annotations=read_only)
    def get_case(case_id: str) -> dict[str, Any]:
        """Read a case including its role-specific claim IDs."""
        try:
            return service.get_case(case_id).model_dump(mode="json")
        except (ValueError, LookupError) as exc:
            raise ToolError(str(exc)) from exc

    @server.tool(annotations=read_only)
    def get_evidence_batch(claim_ids: list[str]) -> dict[str, Any]:
        """Read evidence for claim IDs; errors identify missing IDs without hiding successes."""
        results, errors = [], []
        for claim_id in claim_ids:
            try:
                results.append(service.get_evidence(claim_id))
            except (ValueError, LookupError) as exc:
                errors.append({"claim_id": claim_id, "error": str(exc)})
        return TypeAdapter(dict[str, Any]).dump_python({"results": results, "errors": errors}, mode="json")

    if commands is not None:
        @server.tool()
        def import_and_process_document(
            mode: Literal["fixture", "live"],
            title: str | None = None,
            text: str | None = None,
            url: str | None = None,
            source_url: str | None = None,
        ) -> dict[str, Any]:
            """Import text or a URL and process it synchronously. Fixture handles demo text only.

            Existing patterns may need recomputation; call discover_patterns explicitly.
            """
            try:
                document = commands.import_document(title=title, text=text, url=url, source_url=source_url)
            except (ValueError, LookupError) as exc:
                raise ToolError(str(exc)) from exc
            error = None
            try:
                processing = commands.process(document.id, mode)
                errors = processing["errors"]
            except Exception as exc:  # noqa: BLE001 - preserve the imported document on failure
                processing = service.get_document_processing(document.id).model_dump(mode="json")
                error = str(exc)
                errors = [{"message": error}]
            result = {
                "mode": mode,
                "document_id": document.id,
                "document": service.get_document(document.id).model_dump(mode="json"),
                "processing": TypeAdapter(dict[str, Any]).dump_python(processing, mode="json"),
                "case_ids": processing["case_ids"],
                "errors": errors,
            }
            if error is not None:
                result["error"] = error
            return result

        @server.tool()
        def discover_patterns(mode: Literal["fixture", "live"]) -> dict[str, Any]:
            """Recompute patterns across all cases in the database, not just one document.

            Fixture mode supports only the built-in demo cases; live uses the configured model.
            """
            try:
                pattern_ids = commands.discover(mode)
            except (ValueError, LookupError) as exc:
                raise ToolError(str(exc)) from exc
            return {"mode": mode, "pattern_ids": pattern_ids, "pattern_count": len(pattern_ids)}

    return server
