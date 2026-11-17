from baseline.domain.models import CaseDTO, ClaimDTO, DocumentDTO, DocumentProcessingDTO, PatternDTO
from baseline.domain.ports import Repository


class QueryService:
    def __init__(self, repository: Repository):
        self.repository = repository

    def list_documents(self) -> list[DocumentDTO]:
        return self.repository.list_documents()

    def browse_library(self, kind: str, query: str, limit: int, offset: int, **filters):
        return self.repository.browse_library(kind, query, limit, offset, **filters)

    def browse_origin_groups(self, query: str, limit: int, offset: int):
        return self.repository.browse_origin_groups(query, limit, offset)

    def get_document(self, document_id: str) -> DocumentDTO:
        document = self.repository.get_document(document_id)
        if document is None:
            raise LookupError(f"document not found: {document_id}")
        return document

    def list_claims(self, document_id: str | None = None) -> list[ClaimDTO]:
        return self.repository.list_claims(document_id)

    def get_claim(self, claim_id: str) -> ClaimDTO:
        claim = self.repository.get_claim(claim_id)
        if claim is None:
            raise LookupError(f"claim not found: {claim_id}")
        return claim

    def get_document_processing(self, document_id: str) -> DocumentProcessingDTO:
        from baseline.cases import unbuilt_cases

        self.get_document(document_id)
        drafts = self.repository.list_case_drafts(document_id)
        issues = unbuilt_cases(self.repository, document_id)
        unbuilt_ids = {issue.draft_id for issue in issues}
        case_ids = sorted({draft.case_id for draft in drafts
                           if draft.case_id and draft.draft.id not in unbuilt_ids})
        return DocumentProcessingDTO(
            document_id=document_id, claim_count=len(self.repository.list_claims(document_id)),
            case_draft_count=len(drafts), case_count=len(case_ids), case_ids=case_ids,
            unbuilt_cases=issues,
        )

    def get_case(self, case_id: str) -> CaseDTO:
        case = self.repository.get_case(case_id)
        if case is None:
            raise LookupError(f"case not found: {case_id}")
        return case

    def search_cases(
        self, query: str, limit: int = 10, entity_id: str | None = None, offset: int = 0
    ) -> list[CaseDTO]:
        needle = query.strip().casefold()
        return [
            case
            for case in self.repository.list_cases()
            if (not entity_id or case.primary_entity_id == entity_id)
            and (not needle or needle in case.model_dump_json().casefold())
        ][offset:offset + limit]

    def get_baseline(self, pattern_id: str) -> PatternDTO:
        pattern = self.repository.get_pattern(pattern_id)
        if pattern is None:
            raise LookupError(f"pattern not found: {pattern_id}")
        return pattern

    def search_baselines(
        self, query: str, limit: int = 10, status: str | None = None, offset: int = 0
    ) -> list[PatternDTO]:
        needle = query.strip().casefold()
        return [
            pattern
            for pattern in self.repository.list_patterns()
            if (pattern.status == status if status else pattern.status not in {"archived", "superseded"})
            and (not needle or needle in pattern.model_dump_json().casefold())
        ][offset:offset + limit]

    def get_evidence(self, claim_id: str) -> dict:
        claim = self.get_claim(claim_id)
        document = self.get_document(claim.document_id)
        start, end = claim.evidence.start, claim.evidence.end
        context = (
            document.normalized_text[
                max(0, start - 120) : min(len(document.normalized_text), end + 120)
            ]
            if start is not None and end is not None
            else None
        )
        return {
            "claim_id": claim_id,
            "claim": claim.model_dump(mode="json"),
            "document_id": document.id,
            "title": document.title,
            "source_url": document.source_url,
            "source_kind": document.source_kind,
            "extraction_mode": document.extraction_mode,
            "source_reliability": document.source_reliability,
            "published_at": document.published_at,
            "quote": claim.evidence.quote,
            "start": start,
            "end": end,
            "context": context,
            "review_state": claim.review_state,
        }

    def get_evidence_batch(self, claim_ids: list[str]) -> dict:
        results, errors = [], []
        for claim_id in claim_ids:
            try:
                results.append(self.get_evidence(claim_id))
            except (LookupError, ValueError) as exc:
                errors.append({"claim_id": claim_id, "error": str(exc)})
        return {"results": results, "errors": errors}
