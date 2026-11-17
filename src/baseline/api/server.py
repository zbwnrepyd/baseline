import os
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from baseline.domain.models import (
    BrowsePage,
    CaseDTO,
    CaseSummaryDTO,
    ClaimDTO,
    ClaimSummaryDTO,
    DocumentDTO,
    DocumentProcessingDTO,
    DocumentSummaryDTO,
    FeedbackDTO,
    OriginGroupDTO,
    PatternDTO,
    PatternSummaryDTO,
    StoredCaseDraft,
)
from baseline.domain.ports import Repository
from baseline.services.commands import CommandService
from baseline.services.query import QueryService
from baseline.store.sqlite import SQLiteRepository


class DocumentImport(BaseModel):
    title: str | None = None
    text: str | None = None
    url: str | None = None
    source_url: str | None = None


class ProcessRequest(BaseModel):
    document_id: str
    mode: Literal["fixture", "live"]


class DiscoverRequest(BaseModel):
    mode: Literal["fixture", "live"]


class EvidenceBatchRequest(BaseModel):
    claim_ids: list[str]


def create_app(repository: Repository | None = None) -> FastAPI:
    repo = repository or SQLiteRepository(
        os.environ.get("BASELINE_DB_PATH", "data/baseline.sqlite3")
    )
    service = QueryService(repo)
    commands = CommandService(repo)
    app = FastAPI(title="Baseline API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/library/{kind}", response_model=BrowsePage[
        DocumentSummaryDTO | ClaimSummaryDTO | CaseSummaryDTO | PatternSummaryDTO
    ])
    def browse_library(
        kind: Literal["documents", "claims", "cases", "patterns"], query: str = "",
        limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
        status: str | None = None, document_id: str | None = None,
        claim_id: str | None = None, case_id: str | None = None,
    ):
        filters = {"status": status, "document_id": document_id, "claim_id": claim_id, "case_id": case_id}
        allowed = {"documents": {"status"}, "claims": {"document_id"},
                   "cases": {"document_id", "claim_id"}, "patterns": {"status", "case_id"}}
        if any(value is not None and key not in allowed[kind] for key, value in filters.items()):
            raise HTTPException(status_code=400, detail="filter is not supported for this list")
        return service.browse_library(kind, query, limit, offset, **filters)

    @app.get("/api/origin-groups", response_model=BrowsePage[OriginGroupDTO])
    def browse_origin_groups(
        query: str = "", limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ):
        return service.browse_origin_groups(query, limit, offset)

    @app.get("/api/documents", response_model=list[DocumentDTO])
    def list_documents() -> list[DocumentDTO]:
        return service.list_documents()

    @app.post("/api/documents", response_model=DocumentDTO, status_code=201)
    def import_document(body: DocumentImport) -> DocumentDTO:
        try:
            return commands.import_document(**body.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/documents/{document_id}", response_model=DocumentDTO)
    def get_document(document_id: str) -> DocumentDTO:
        try:
            return service.get_document(document_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/claims", response_model=list[ClaimDTO])
    def list_claims(document_id: str | None = None) -> list[ClaimDTO]:
        return service.list_claims(document_id)

    @app.get("/api/claims/{claim_id}", response_model=ClaimDTO)
    def get_claim(claim_id: str) -> ClaimDTO:
        try:
            return service.get_claim(claim_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/documents/{document_id}/processing", response_model=DocumentProcessingDTO)
    def get_document_processing(document_id: str) -> DocumentProcessingDTO:
        try:
            return service.get_document_processing(document_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/cases", response_model=list[CaseDTO])
    def search_cases(
        query: str = "", limit: int = Query(default=100, ge=1, le=100), entity_id: str | None = None,
        offset: int = Query(default=0, ge=0),
    ) -> list[CaseDTO]:
        return service.search_cases(query, limit, entity_id, offset)

    @app.get("/api/cases/{case_id}", response_model=CaseDTO)
    def get_case(case_id: str) -> CaseDTO:
        try:
            return service.get_case(case_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/cases/{case_id}/drafts", response_model=list[StoredCaseDraft])
    def get_case_drafts(case_id: str) -> list[StoredCaseDraft]:
        try:
            service.get_case(case_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return [
            draft
            for doc in repo.list_documents()
            for draft in repo.list_case_drafts(doc.id)
            if draft.case_id == case_id
        ]

    @app.get("/api/patterns", response_model=list[PatternDTO])
    def search_patterns(
        query: str = "", limit: int = Query(default=100, ge=1, le=100), status: str | None = None,
        offset: int = Query(default=0, ge=0),
    ) -> list[PatternDTO]:
        return service.search_baselines(query, limit, status, offset)

    @app.get("/api/patterns/{pattern_id}", response_model=PatternDTO)
    def get_pattern(pattern_id: str) -> PatternDTO:
        try:
            return service.get_baseline(pattern_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/evidence/{claim_id}")
    def get_evidence(claim_id: str) -> dict:
        try:
            return service.get_evidence(claim_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/evidence/batch")
    def get_evidence_batch(body: EvidenceBatchRequest) -> dict:
        return service.get_evidence_batch(body.claim_ids)

    @app.post("/api/process")
    def process(body: ProcessRequest) -> dict:
        try:
            result = commands.process(body.document_id, body.mode)
            if result["errors"]:
                raise HTTPException(status_code=422, detail=result)
            return result
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, TypeError, RuntimeError, httpx.HTTPError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/discover")
    def discover(body: DiscoverRequest) -> dict:
        try:
            return {"mode": body.mode, "scope": "all", "pattern_ids": commands.discover(body.mode)}
        except (ValueError, TypeError, RuntimeError, httpx.HTTPError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/demo")
    def demo() -> dict:
        try:
            return commands.demo()
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/feedback")
    def feedback(body: FeedbackDTO) -> dict:
        try:
            commands.record_feedback(body)
            return {"id": body.id, "status": "recorded"}
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/search")
    def search(query: str = "", limit: int = Query(default=100, ge=1, le=100)) -> dict:
        return {
            "cases": service.search_cases(query, limit),
            "patterns": service.search_baselines(query, limit),
        }

    return app
