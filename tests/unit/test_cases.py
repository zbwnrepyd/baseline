from baseline.domain.models import (
    CaseDraft,
    ClaimDTO,
    ClaimRef,
    DocumentDTO,
    EntityRef,
    Evidence,
    ExtractionResult,
)
from baseline.store.sqlite import SQLiteRepository


def prepare(repo, title, date, *, origin=None, action="推出免费工具", quote=None):
    text = quote or f"甲公司{action}。"
    doc = repo.save_document(DocumentDTO(title=title, raw_text=text, normalized_text=text,
                                         content_hash=title, origin_group_id=origin))
    claim = ClaimDTO(document_id=doc.id, subject=EntityRef(text="甲公司", kind="company"),
                     predicate="推出", object=EntityRef(text="免费工具"),
                     evidence=Evidence(quote=text, start=0, end=len(text)))
    draft = CaseDraft(subject_text="甲公司", time_start=date, time_end=date,
                      action=action, pattern_text=action,
                      claim_refs=[ClaimRef(claim_index=0, role="action")])
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    return doc, draft, claim


def test_build_merges_same_event_and_keeps_evidence_without_fabricating_origin(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    one, _, _ = prepare(repo, "one", "2026-01", origin="origin-1")
    two, _, _ = prepare(repo, "two", "2026-01")
    for doc in (one, two):
        resolve_document(repo, doc.id)
    ids = build_for_document(repo, one.id)
    assert build_for_document(repo, one.id) == ids
    assert build_for_document(repo, two.id) == ids
    case = repo.get_case(ids[0])
    assert len(case.action_claim_ids) == 2
    assert case.source_origin_ids == ["origin-1"]
    assert case.outcome_summary is None


def test_different_times_do_not_merge_even_when_action_is_identical(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    one, _, _ = prepare(repo, "one", "2025-01")
    two, _, _ = prepare(repo, "two", "2026-01")
    for doc in (one, two):
        resolve_document(repo, doc.id)
    assert build_for_document(repo, one.id) != build_for_document(repo, two.id)


def test_invalid_action_evidence_is_not_a_case(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", "2026-01")
    claim.evidence = Evidence(quote="不存在", start=0, end=3)
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == []


def test_reextract_with_new_draft_id_reuses_case_and_claim(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", "2026-01")
    resolve_document(repo, doc.id)
    before = build_for_document(repo, doc.id)
    draft = draft.model_copy(update={"id": "new-draft"})
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == before
    assert len(repo.list_cases()) == 1
    assert len(repo.get_case(before[0]).action_claim_ids) == 1


def test_same_claim_with_distinct_dated_drafts_does_not_collapse(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", "2025-01")
    later = draft.model_copy(update={"id": "later", "time_start": "2026-01", "time_end": "2026-01"})
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft, later]))
    resolve_document(repo, doc.id)
    assert len(build_for_document(repo, doc.id)) == 2


def test_missing_time_does_not_merge_different_documents(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    docs = [prepare(repo, title, None)[0] for title in ("one", "two")]
    for doc in docs:
        resolve_document(repo, doc.id)
    assert build_for_document(repo, docs[0].id) != build_for_document(repo, docs[1].id)
