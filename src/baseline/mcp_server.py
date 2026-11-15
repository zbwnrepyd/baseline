from typing import Annotated, Any, Literal
from urllib.parse import quote

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, TypeAdapter

from baseline.domain.models import CaseDTO, ClaimDTO, DocumentDTO, DocumentProcessingDTO, PatternDTO
from baseline.domain.ports import QueryService
from baseline.services.commands import CommandService


class PatternResults(BaseModel):
    results: list[PatternDTO]
    limit: int
    offset: int
    has_more: bool


class PatternDetail(PatternDTO):
    cases: list[CaseDTO]


class CaseResults(BaseModel):
    results: list[CaseDTO]
    limit: int
    offset: int
    has_more: bool


class EvidenceResult(BaseModel):
    claim_id: str
    claim: ClaimDTO
    document_id: str
    title: str
    source_url: str | None
    source_kind: str
    extraction_mode: Literal["fixture", "live"] | None = None
    source_reliability: int | None
    published_at: str | None
    quote: str
    start: int | None
    end: int | None
    context: str | None
    review_state: str


class EvidenceError(BaseModel):
    claim_id: str
    error: str


class EvidenceBatch(BaseModel):
    results: list[EvidenceResult]
    errors: list[EvidenceError]


class DocumentDetail(BaseModel):
    document: DocumentDTO
    claims: list[ClaimDTO]
    processing: DocumentProcessingDTO
    ui_path: str


class DocumentSummary(BaseModel):
    id: str
    title: str
    source_url: str | None
    source_kind: str
    extraction_mode: Literal["fixture", "live"] | None
    status: str
    ui_path: str


class DocumentResults(BaseModel):
    results: list[DocumentSummary]
    total: int
    limit: int
    offset: int


class ProcessingError(BaseModel):
    message: str
    segment_index: int | None = None


class ProcessingResult(DocumentProcessingDTO):
    mode: Literal["fixture", "live"] | None = None
    errors: list[ProcessingError] | None = None
    patterns_need_recompute: bool | None = None


class ImportResult(BaseModel):
    mode: Literal["fixture", "live"]
    document_id: str
    document: DocumentDTO
    processing: ProcessingResult
    case_ids: list[str]
    errors: list[ProcessingError]
    error: str | None = None
    ui_path: str


class DiscoveryResult(BaseModel):
    mode: Literal["fixture", "live"]
    scope: Literal["all"]
    pattern_ids: list[str]
    pattern_count: int


def create_server(service: QueryService, commands: CommandService | None = None) -> MCPServer:
    """Create an MCP server backed by the supplied services."""
    server = MCPServer("Baseline")
    read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)

    @server.tool(annotations=read_only)
    def search_baselines(
        query: str,
        limit: Annotated[int, Field(ge=1, le=100)] = 10,
        status: Literal[
            "candidate", "active", "needs_recompute", "disputed", "superseded", "archived"
        ] | None = None,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> PatternResults:
        """Search patterns and baselines, optionally filtering by status.

        A needs_recompute status means the pattern awaits a new discovery run.
        """
        patterns = service.search_baselines(query, limit=limit + 1, status=status, offset=offset)
        return {"results": [pattern.model_dump(mode="json") for pattern in patterns[:limit]],
                "limit": limit, "offset": offset, "has_more": len(patterns) > limit}

    @server.tool(annotations=read_only)
    def get_baseline(pattern_id: str) -> PatternDetail:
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
    def search_cases(
        query: str, entity_id: str | None = None, limit: Annotated[int, Field(ge=1, le=100)] = 10,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> CaseResults:
        """Search cases, optionally filtering by primary entity."""
        cases = service.search_cases(query, limit=limit + 1, entity_id=entity_id, offset=offset)
        return {"results": [case.model_dump(mode="json") for case in cases[:limit]],
                "limit": limit, "offset": offset, "has_more": len(cases) > limit}

    @server.tool(annotations=read_only)
    def get_evidence(claim_id: str) -> EvidenceResult:
        """Get a claim's source document and quoted evidence."""
        try:
            evidence = service.get_evidence(claim_id)
        except (ValueError, LookupError) as exc:
            raise ToolError(str(exc)) from exc
        return TypeAdapter(dict[str, Any]).dump_python(evidence, mode="json")

    @server.tool(annotations=read_only)
    def list_documents(
        query: str = "",
        limit: Annotated[int, Field(ge=1, le=100)] = 10,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> DocumentResults:
        """List document summaries, optionally matching the title or source URL."""
        needle = query.strip().casefold()
        documents = [doc for doc in service.list_documents()
                     if not needle or needle in doc.title.casefold()
                     or needle in (doc.source_url or "").casefold()]
        return {
            "results": [{
                "id": doc.id, "title": doc.title, "source_url": doc.source_url,
                "source_kind": doc.source_kind, "extraction_mode": doc.extraction_mode,
                "status": doc.status,
                "ui_path": f"/?view=documents&document={quote(doc.id, safe='')}",
            } for doc in documents[offset:offset + limit]],
            "total": len(documents), "limit": limit, "offset": offset,
        }

    @server.tool(annotations=read_only)
    def get_document(document_id: str) -> DocumentDetail:
        """Read a document, its claims, and the current processing report."""
        try:
            return {
                "document": service.get_document(document_id).model_dump(mode="json"),
                "claims": [claim.model_dump(mode="json") for claim in service.list_claims(document_id)],
                "processing": service.get_document_processing(document_id).model_dump(mode="json"),
                "ui_path": f"/?view=documents&document={quote(document_id, safe='')}",
            }
        except (ValueError, LookupError) as exc:
            raise ToolError(str(exc)) from exc

    @server.tool(annotations=read_only)
    def get_case(case_id: str) -> CaseDTO:
        """Read a case including its role-specific claim IDs."""
        try:
            return service.get_case(case_id).model_dump(mode="json")
        except (ValueError, LookupError) as exc:
            raise ToolError(str(exc)) from exc

    @server.tool(annotations=read_only)
    def get_evidence_batch(claim_ids: list[str]) -> EvidenceBatch:
        """Read evidence for claim IDs. Check errors even when isError is false.

        results contains successes and errors identifies missing IDs.
        """
        return TypeAdapter(dict[str, Any]).dump_python(
            service.get_evidence_batch(claim_ids), mode="json"
        )

    if commands is not None:
        @server.tool()
        def import_and_process_document(
            mode: Literal["fixture", "live"],
            title: str | None = None,
            text: str | None = None,
            url: str | None = None,
            source_url: str | None = None,
        ) -> ImportResult:
            """Import and process either title + text or a url, synchronously.

            source_url is an optional source link for the title + text form.
            Fixture handles demo text only. A nonempty errors list means processing failed
            or was partial; the document may already be imported even when isError is false.
            Check errors before treating processing as successful.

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
                "ui_path": f"/?view=documents&document={quote(document.id, safe='')}",
            }
            if error is not None:
                result["error"] = error
            return result

        @server.tool()
        def discover_patterns(mode: Literal["fixture", "live"]) -> DiscoveryResult:
            """Recompute patterns across all cases in the database, not just one document.

            Fixture mode supports only the built-in demo cases; live uses the configured model.
            """
            try:
                pattern_ids = commands.discover(mode)
            except (ValueError, LookupError) as exc:
                raise ToolError(str(exc)) from exc
            return {"mode": mode, "scope": "all", "pattern_ids": pattern_ids, "pattern_count": len(pattern_ids)}

    return server
