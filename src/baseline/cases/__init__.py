"""Build traceable cases from extracted drafts."""

import calendar
import unicodedata
from datetime import date
from difflib import SequenceMatcher

from baseline.domain.models import (
    CaseBuildIssue,
    CaseDTO,
    ClaimDTO,
    DocumentDTO,
    EntityAliasDTO,
    EntityDTO,
    StoredCaseDraft,
)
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


def _refresh_origins(repo: Repository, case: CaseDTO) -> None:
    origins = set()
    for role in ("action", "context", "outcome", "counter"):
        for claim_id in getattr(case, f"{role}_claim_ids"):
            claim = repo.get_claim(claim_id)
            document = repo.get_document(claim.document_id) if claim else None
            if document and document.origin_group_id:
                origins.add(document.origin_group_id)
    case.source_origin_ids = sorted(origins)


def _subject_overrides(repo: Repository, document_id: str) -> set[str]:
    active = repo.list_claims(document_id)
    result = set()
    for item in repo.list_feedback():
        if item.target_type != "claim" or not (
            (item.operation == "correct_claim" and "subject" in item.payload.get("changes", {}))
            or (item.operation == "link_entity"
                and item.payload.get("role", item.payload.get("field", "subject")) == "subject")
        ):
            continue
        if any(claim.id == item.target_id for claim in active):
            result.add(item.target_id)
            continue
        old = repo.get_claim(item.target_id)
        if old is None or old.document_id != document_id:
            continue
        anchors = (item.payload.get("_claim_anchor"), old.feedback_anchor())
        matches = [claim for claim in active if claim.feedback_anchor() in anchors]
        if len(matches) == 1:
            result.add(matches[0].id)
    return result


def _shares_action_evidence(repo: Repository, case: CaseDTO, actions: list[ClaimDTO]) -> bool:
    return any(old.feedback_anchor() == claim.feedback_anchor()
               for claim_id in case.action_claim_ids if (old := repo.get_claim(claim_id)) is not None
               for claim in actions)


def _draft_actions(
    repo: Repository,
    document: DocumentDTO,
    stored: StoredCaseDraft,
    entities: dict[str, EntityDTO],
    aliases: list[EntityAliasDTO],
    subject_overrides: set[str],
) -> tuple[list[ClaimDTO], str | None]:
    actions = []
    reasons = []
    subject = _key(stored.draft.subject_text)
    for ref in stored.claim_refs:
        if ref.role != "action":
            continue
        claim = repo.get_claim(ref.claim_id)
        if claim is None or claim.document_id != document.id:
            reasons.append("行动陈述不存在或不属于本文。")
            continue
        if not claim.subject.entity_id:
            reasons.append(f"行动主体“{claim.subject.text}”尚未解析，请修正主体。")
            continue
        if claim.review_state != "auto":
            reasons.append("行动陈述待修正，请检查主体和原文引句。")
            continue
        if claim.modality not in ("observed", "reported"):
            reasons.append("行动陈述是观点、预测或假设，不能作为已发生行动。")
            continue
        if claim.event_status != "actual":
            reasons.append("行动尚未确认实际发生（计划、否定、不确定或旧抽取状态缺失），请核对或重抽。")
            continue
        entity = entities.get(claim.subject.entity_id)
        names = {claim.subject.text, claim.subject.resolved_name}
        if entity:
            names.add(entity.name)
        matches = subject in {_key(name) for name in names if name}
        matches |= any(alias.entity_id == claim.subject.entity_id
                       and alias.normalized_alias == subject for alias in aliases)
        if not matches and claim.id not in subject_overrides:
            reasons.append(
                f"行动主体“{claim.subject.resolved_name or claim.subject.text}”"
                f"与草稿主体“{stored.draft.subject_text}”不匹配。"
            )
            continue
        evidence = claim.evidence
        if (evidence.start is None or evidence.end is None
                or document.normalized_text[evidence.start:evidence.end] != evidence.quote):
            reasons.append("行动引句无法与原文匹配。")
            continue
        actions.append(claim)
    if len({claim.subject.entity_id for claim in actions}) > 1:
        return [], "行动证据指向多个主体，请修正主体。"
    if not actions:
        return [], "；".join(dict.fromkeys(reasons)) or "缺少可用的行动陈述。"
    return actions, None


def unbuilt_cases(repo: Repository, document_id: str) -> list[CaseBuildIssue]:
    document = repo.get_document(document_id)
    if document is None:
        raise LookupError(f"document not found: {document_id}")
    entities = {entity.id: entity for entity in repo.list_entities()}
    aliases = repo.list_entity_aliases()
    subject_overrides = _subject_overrides(repo, document_id)
    issues = []
    for stored in repo.list_case_drafts(document_id):
        actions, reason = _draft_actions(repo, document, stored, entities, aliases, subject_overrides)
        if actions and stored.case_id and repo.get_case(stored.case_id):
            continue
        issues.append(CaseBuildIssue(
            draft_id=stored.draft.id, subject_text=stored.draft.subject_text,
            action=stored.draft.action,
            claim_ids=[ref.claim_id for ref in stored.claim_refs if ref.role == "action"],
            reason=reason or "尚未组装为 Case，请重新处理本文。",
        ))
    return issues


def retire_unbound_cases(
    repo: Repository, document_id: str, *, invalid_draft_ids: set[str] | None = None
) -> None:
    historical = {draft.case_id for draft in repo.list_case_drafts(document_id, include_inactive=True)
                  if draft.case_id}
    invalid = invalid_draft_ids or set()
    current = {draft.case_id for doc in repo.list_documents()
               for draft in repo.list_case_drafts(doc.id)
               if draft.case_id and draft.draft.id not in invalid}
    for case_id in historical - current:
        case = repo.get_case(case_id)
        if case is not None and case.status == "active":
            case.status = "superseded"
            repo.save_case(case)


def build_for_document(repo: Repository, document_id: str) -> list[str]:
    document = repo.get_document(document_id)
    if document is None:
        raise LookupError(f"document not found: {document_id}")
    cases = repo.list_cases()
    entities = {entity.id: entity for entity in repo.list_entities()}
    aliases = repo.list_entity_aliases()
    feedback = repo.list_feedback()
    subject_overrides = _subject_overrides(repo, document_id)
    protected = {case_id for f in feedback if f.target_type == "case"
                 and f.operation in ("merge_cases", "split_case")
                 for case_id in f.payload.get("_case_ids", [f.target_id])}
    result = []
    invalid_draft_ids = set()
    drafts = repo.list_case_drafts(document_id)
    previous_case_ids = {stored.case_id for stored in drafts if stored.case_id}
    for stored in drafts:
        draft = stored.draft
        refs = [(ref, repo.get_claim(ref.claim_id)) for ref in stored.claim_refs]
        actions, reason = _draft_actions(repo, document, stored, entities, aliases, subject_overrides)
        entity_ids = {claim.subject.entity_id for claim in actions}
        if reason:
            invalid_draft_ids.add(draft.id)
            continue
        entity_id = next(iter(entity_ids))
        old = repo.get_case(stored.case_id) if stored.case_id else None
        if old is None:
            action_ids = {claim.id for claim in actions}
            historical_ids = {
                item.case_id for item in repo.list_case_drafts(document_id, include_inactive=True)
                if item.case_id and item.case_id not in protected
                and _key(item.draft.subject_text) == _key(draft.subject_text)
                and _similar(item.draft.action, draft.action)
                and (item.draft.time_start, item.draft.time_end) == (draft.time_start, draft.time_end)
                and {ref.claim_id for ref in item.claim_refs if ref.role == "action"} == action_ids
            }
            retired = [case for case_id in historical_ids
                       if (case := repo.get_case(case_id)) is not None
                       and case.status == "superseded" and case.superseded_by is None
                       and case.primary_entity_id == entity_id]
            if len(retired) == 1:
                old = retired[0]
        if old is not None and old.primary_entity_id != entity_id:
            if old.id in protected:
                raise ValueError("entity change conflicts with case feedback; review required")
            other_action_ids = [claim_id for claim_id in old.action_claim_ids
                                if claim_id not in {claim.id for claim in actions}]
            other_entities = {claim.subject.entity_id for claim_id in other_action_ids
                              if (claim := repo.get_claim(claim_id)) is not None}
            if other_entities - {entity_id}:
                shared_refs = {(ref.claim_id, ref.role) for other in drafts
                               if other.draft.id != draft.id and other.case_id == old.id
                               for ref in other.claim_refs}
                for ref, _ in refs:
                    if (ref.claim_id, ref.role) not in shared_refs:
                        field = f"{ref.role}_claim_ids"
                        setattr(old, field, [claim_id for claim_id in getattr(old, field)
                                             if claim_id != ref.claim_id])
                _refresh_origins(repo, old)
                repo.save_case(old)
                old = None
            else:
                old.primary_entity_id = entity_id
                old.subject_name = entities[entity_id].name if entity_id in entities else draft.subject_text
        if old is None:
            old = next((case for case in cases if case.primary_entity_id == entity_id
                        and case.id not in protected
                        and _similar(case.action, draft.action)
                        and _similar(case.pattern_text, draft.pattern_text)
                        and (_compatible_time(case, draft.time_start, draft.time_end)
                             or (not case.time_start and not draft.time_start
                                 and _shares_action_evidence(repo, case, actions)))), None)
        case = old or CaseDTO(primary_entity_id=entity_id,
                              subject_name=entities[entity_id].name if entity_id in entities else draft.subject_text,
                              time_start=draft.time_start, time_end=draft.time_end,
                              problem=draft.problem, action=draft.action, target=draft.target,
                              mechanism_text=draft.mechanism_text, context=draft.context,
                              outcome_summary=draft.outcome_summary, pattern_text=draft.pattern_text)
        case.status = "active"
        case.superseded_by = None
        for ref, claim in refs:
            if claim is None or claim.document_id != document_id or claim.review_state != "auto":
                continue
            if ref.role == "action" and claim not in actions:
                continue
            field = f"{ref.role}_claim_ids"
            values = getattr(case, field)
            if ref.claim_id not in values:
                values.append(ref.claim_id)
        _refresh_origins(repo, case)
        repo.save_case(case)
        repo.bind_case_draft(draft.id, case.id)
        if not any(existing.id == case.id for existing in cases):
            cases.append(case)
        if case.id not in result:
            result.append(case.id)
    retire_unbound_cases(repo, document_id, invalid_draft_ids=invalid_draft_ids)
    affected = previous_case_ids | set(result) | {stored.case_id for stored in repo.list_case_drafts(
        document_id, include_inactive=True) if stored.case_id}
    for case_id in affected:
        case = repo.get_case(case_id)
        if case is None or case.status != "active":
            continue
        valid = []
        for doc in repo.list_documents():
            overrides = subject_overrides if doc.id == document_id else _subject_overrides(repo, doc.id)
            for stored in repo.list_case_drafts(doc.id):
                if stored.case_id != case_id:
                    continue
                actions, reason = _draft_actions(repo, doc, stored, entities, aliases, overrides)
                if not reason:
                    valid.append((stored, {claim.id for claim in actions}))
        if not valid:
            case.status = "superseded"
            repo.save_case(case)
            continue
        valid.sort(key=lambda item: item[0].document_id != document_id)
        for field in ("time_start", "time_end", "problem", "action", "target", "mechanism_text",
                      "context", "outcome_summary", "pattern_text"):
            values = [getattr(stored.draft, field) for stored, _ in valid]
            setattr(case, field, next((value for value in values if value), values[0]))
        for role in ("action", "context", "outcome", "counter"):
            ids = []
            for stored, action_ids in valid:
                for ref in stored.claim_refs:
                    claim = repo.get_claim(ref.claim_id)
                    if (ref.role == role and claim is not None and claim.review_state == "auto"
                            and (role != "action" or ref.claim_id in action_ids)
                            and ref.claim_id not in ids):
                        ids.append(ref.claim_id)
            setattr(case, f"{role}_claim_ids", ids)
        _refresh_origins(repo, case)
        repo.save_case(case)
    return result
