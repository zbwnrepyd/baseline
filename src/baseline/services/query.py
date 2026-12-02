from collections import Counter
from zoneinfo import ZoneInfo

from baseline.domain.models import (
    BrowsePage,
    CaseDayDTO,
    CaseDayPageDTO,
    CaseDTO,
    ClaimDTO,
    DocumentDTO,
    DocumentProcessingDTO,
    PatternDTO,
)
from baseline.domain.ports import Embedder, Repository
from baseline.retrieval import RelatedSearch, record_text


class QueryService:
    def __init__(self, repository: Repository, *, embedder: Embedder | None = None):
        self.repository = repository
        self._related = RelatedSearch(lambda: embedder if embedder is not None else self._local_embedder())

    @staticmethod
    def _local_embedder() -> Embedder:
        from baseline.discovery import SentenceTransformerEmbedder

        return SentenceTransformerEmbedder(local_files_only=True)

    def list_documents(self) -> list[DocumentDTO]:
        return self.repository.list_documents()

    def browse_library(self, kind: str, query: str, limit: int, offset: int, *, search_mode: str = "keyword", **filters):
        if search_mode == "keyword" or not query.strip() or kind not in {"claims", "cases"}:
            return self.repository.browse_library(kind, query, limit, offset, **filters)
        candidates = self.repository.browse_library(kind, "", 2147483647, 0, **filters).items
        exact = self.repository.browse_library(kind, query, 2147483647, 0, **filters).items
        exact_ids = {item.id for item in exact}
        needle = query.strip().casefold()
        entities = self.repository.list_entities()
        aliases = self.repository.list_entity_aliases()
        identities = {entity.id for entity in entities if entity.name.casefold() == needle}
        identities.update(alias.entity_id for alias in aliases
                          if alias.alias.casefold() == needle or alias.normalized_alias == needle)
        names = {entity.name.casefold() for entity in entities if entity.id in identities}
        names.update(alias.alias.casefold() for alias in aliases if alias.entity_id in identities)
        texts = {item.id: record_text(item) for item in candidates}
        participants = {}
        participant_names = {}
        if kind == "cases":
            claims = {claim.id: claim for claim in self.repository.list_claims()}
            for case in self.repository.list_cases():
                if case.id not in texts:
                    continue
                action_claims = [claims[cid] for cid in case.action_claim_ids if cid in claims]
                texts[case.id] += "\n" + "\n".join(claim.evidence.quote for claim in action_claims)
                participants[case.id] = {case.primary_entity_id} | {
                    ref.entity_id for claim in action_claims for ref in (claim.subject, claim.object)
                    if ref.entity_id
                }
                participant_names[case.id] = {case.subject_name.casefold()} | {
                    name.casefold() for claim in action_claims for ref in (claim.subject, claim.object)
                    for name in (ref.text, ref.resolved_name) if name
                }
                if any(needle in claim.evidence.quote.casefold() for claim in action_claims):
                    exact_ids.add(case.id)
        entity_matches = set()
        for item in candidates:
            if kind == "claims":
                mentioned = {item.subject.entity_id, item.object.entity_id} & identities or {
                    value.casefold() for ref in (item.subject, item.object)
                    for value in (ref.text, ref.resolved_name) if value
                } & names
            else:
                mentioned = participants.get(item.id, {item.primary_entity_id}) & identities or participant_names.get(item.id, set()) & names
            if mentioned:
                entity_matches.add(item.id)
        warning = None
        if identities:
            # A complete known name or alias is a lookup cue for records mentioning that identity.
            matches = [item.model_copy(update={"match_kind": "keyword"}) for item in candidates if item.id in entity_matches]
        else:
            try:
                matches = self._related.rank(kind, query.strip(), candidates, exact_ids, search_texts=texts)
            except (RuntimeError, OSError, ImportError, ValueError):
                matches = [item.model_copy(update={"match_kind": "keyword"}) for item in candidates if item.id in exact_ids]
                warning = "相似检索暂不可用，当前仅显示关键词匹配结果。可重试相似查询。"
        items = matches[offset:offset + limit]
        return BrowsePage(items=items, total=len(matches), limit=limit, offset=offset,
                          has_more=offset + len(items) < len(matches), search_warning=warning)

    def browse_document_days(self, query: str, limit: int, offset: int, **filters):
        return self.repository.browse_document_days(query, limit, offset, **filters)

    def browse_case_days(
        self, query: str, limit: int, offset: int, *, oldest_first: bool, search_mode: str,
    ) -> CaseDayPageDTO:
        if not query.strip():
            return self.repository.browse_case_days(limit, offset, oldest_first=oldest_first)

        matches = self.browse_library("cases", query, 2147483647, 0, search_mode=search_mode)
        shanghai = ZoneInfo("Asia/Shanghai")
        counts = Counter(
            item.added_at.astimezone(shanghai).date().isoformat() if item.added_at else None
            for item in matches.items
        )
        dates = sorted((day for day in counts if day is not None), reverse=not oldest_first)
        days = [CaseDayDTO(day=day, case_count=counts[day]) for day in dates]
        if counts[None]:
            days.append(CaseDayDTO(day=None, case_count=counts[None]))
        return CaseDayPageDTO(
            items=days[offset:offset + limit], case_total=matches.total,
            total=len(days), limit=limit, offset=offset, has_more=offset + limit < len(days),
            search_warning=matches.search_warning,
        )

    def browse_discovery_runs(self, mode: str, limit: int, offset: int):
        return self.repository.browse_discovery_runs(mode, limit, offset)

    def browse_origin_groups(self, query: str, limit: int, offset: int):
        return self.repository.browse_origin_groups(query, limit, offset)

    def browse_entities(self, query: str, limit: int, offset: int, *, entity_id: str | None = None):
        return self.repository.browse_entities(query, limit, offset, entity_id=entity_id)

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
