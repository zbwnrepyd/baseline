"""Build traceable cases from extracted drafts."""

import calendar
import unicodedata
from datetime import date
from difflib import SequenceMatcher

from baseline.domain.models import CaseDTO
from baseline.domain.ports import Repository


def _key(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _bounds(value: str) -> tuple[date, date] | None:
    try:
        parts = [int(part) for part in value.split("-")]
        if len(parts) == 1:
            return date(parts[0], 1, 1), date(parts[0], 12, 31)
        if len(parts) == 2:
            return date(parts[0], parts[1], 1), date(parts[0], parts[1], calendar.monthrange(*parts)[1])
        if len(parts) == 3:
            day = date(*parts)
            return day, day
    except ValueError:
        pass
    return None


def _compatible_time(case: CaseDTO, start: str | None, end: str | None) -> bool:
    if not (case.time_start and start):
        return False
    a, b = _bounds(case.time_start), _bounds(case.time_end or case.time_start)
    c, d = _bounds(start), _bounds(end or start)
    return bool(a and b and c and d and a[0] <= d[1] and c[0] <= b[1])


def _similar(left: str, right: str) -> bool:
    left, right = _key(left), _key(right)
    return bool(left and right and SequenceMatcher(None, left, right).ratio() >= 0.9)


def build_for_document(repo: Repository, document_id: str) -> list[str]:
    document = repo.get_document(document_id)
    if document is None:
        raise LookupError(f"document not found: {document_id}")
    cases = repo.list_cases()
    aliases = repo.list_entity_aliases()
    feedback = repo.list_feedback()
    protected = {f.target_id for f in feedback if f.target_type == "case"
                 and f.operation in ("merge_cases", "split_case")}
    result = []
    for stored in repo.list_case_drafts(document_id):
        draft = stored.draft
        refs = [(ref, repo.get_claim(ref.claim_id)) for ref in stored.claim_refs]
        actions = [claim for ref, claim in refs if ref.role == "action" and claim is not None
                   and claim.document_id == document_id and claim.review_state == "auto"
                   and claim.subject.entity_id
                   and (_key(claim.subject.text) == _key(draft.subject_text)
                        or any(alias.entity_id == claim.subject.entity_id
                               and alias.normalized_alias == _key(draft.subject_text)
                               for alias in aliases))
                   and claim.evidence.start is not None and claim.evidence.end is not None
                   and document.normalized_text[claim.evidence.start:claim.evidence.end]
                   == claim.evidence.quote]
        entity_ids = {claim.subject.entity_id for claim in actions}
        if len(entity_ids) != 1:
            continue
        entity_id = next(iter(entity_ids))
        old = repo.get_case(stored.case_id) if stored.case_id else None
        if old is None:
            old = next((case for case in cases if case.primary_entity_id == entity_id
                        and case.id not in protected
                        and _similar(case.action, draft.action)
                        and _similar(case.pattern_text, draft.pattern_text)
                        and (_compatible_time(case, draft.time_start, draft.time_end)
                             or (not case.time_start and not draft.time_start
                                 and any(claim.id in case.action_claim_ids for claim in actions)))), None)
        case = old or CaseDTO(primary_entity_id=entity_id, subject_name=draft.subject_text,
                              time_start=draft.time_start, time_end=draft.time_end,
                              problem=draft.problem, action=draft.action, target=draft.target,
                              mechanism_text=draft.mechanism_text, context=draft.context,
                              outcome_summary=draft.outcome_summary, pattern_text=draft.pattern_text)
        for ref, claim in refs:
            if claim is None or claim.document_id != document_id or claim.review_state != "auto":
                continue
            field = f"{ref.role}_claim_ids"
            values = getattr(case, field)
            if ref.claim_id not in values:
                values.append(ref.claim_id)
        origins = set()
        for role in ("action", "context", "outcome", "counter"):
            for claim_id in getattr(case, f"{role}_claim_ids"):
                linked_claim = repo.get_claim(claim_id)
                linked_doc = repo.get_document(linked_claim.document_id) if linked_claim else None
                if linked_doc and linked_doc.origin_group_id:
                    origins.add(linked_doc.origin_group_id)
        case.source_origin_ids = sorted(origins)
        repo.save_case(case)
        repo.bind_case_draft(draft.id, case.id)
        if old is None:
            cases.append(case)
        if case.id not in result:
            result.append(case.id)
    return result
