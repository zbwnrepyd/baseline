import sqlite3

import pytest
from test_cases import prepare

from baseline.cases import build_for_document
from baseline.domain.models import FeedbackDTO, PatternCaseLink, PatternDTO
from baseline.resolve import resolve_document
from baseline.review import apply_feedback
from baseline.store.sqlite import SQLiteRepository


def _build(repo, doc):
    resolve_document(repo, doc.id)
    return build_for_document(repo, doc.id)[0]


def test_merge_and_reextract_keep_case_and_feedback(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    doc1, _, _ = prepare(repo, "one", "2025-01", origin="one")
    doc2, draft, claim = prepare(repo, "two", "2026-01", origin="two")
    target, source = _build(repo, doc1), _build(repo, doc2)
    feedback = FeedbackDTO(target_type="case", target_id=target, operation="merge_cases",
                           payload={"case_id": source})
    apply_feedback(repo, feedback)
    assert repo.get_case(source).status == "superseded"
    assert repo.get_case(source).superseded_by == target
    assert [case.id for case in repo.list_cases()] == [target]
    assert set(repo.get_case(target).source_origin_ids) == {"one", "two"}
    assert repo.list_case_drafts(doc2.id)[0].case_id == target
    assert repo.list_feedback()[0].id == feedback.id
    repo = SQLiteRepository(tmp_path / "db")
    from baseline.domain.models import ExtractionResult
    repo.save_extraction(ExtractionResult(document_id=doc2.id, claims=[claim],
                                          case_drafts=[draft.model_copy(update={"id": "new"})]))
    assert _build(repo, doc2) == target
    assert len(repo.list_cases()) == 1


def test_split_survives_reextract_and_automatic_matching(tmp_path):
    from baseline.domain.models import ExtractionResult

    repo = SQLiteRepository(tmp_path / "db")
    doc1, _, _ = prepare(repo, "one", "2026-01", origin="one")
    doc2, draft, claim = prepare(repo, "two", "2026-01", origin="two")
    target = _build(repo, doc1)
    assert _build(repo, doc2) == target
    apply_feedback(repo, FeedbackDTO(target_type="case", target_id=target,
                                     operation="split_case", payload={"draft_ids": [draft.id]}))
    new_case = repo.list_case_drafts(doc2.id)[0].case_id
    assert new_case != target
    assert repo.get_case(target).source_origin_ids == ["one"]
    assert repo.get_case(new_case).source_origin_ids == ["two"]
    repo = SQLiteRepository(tmp_path / "db")
    repo.save_extraction(ExtractionResult(document_id=doc2.id, claims=[claim],
                                          case_drafts=[draft.model_copy(update={"id": "new"})]))
    assert _build(repo, doc2) == new_case
    assert _build(repo, doc1) == target
    assert len(repo.list_cases()) == 2


def test_pattern_referenced_case_merge_rejected_without_writes(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    doc1, _, _ = prepare(repo, "one", "2025-01")
    doc2, _, _ = prepare(repo, "two", "2026-01")
    target, source = _build(repo, doc1), _build(repo, doc2)
    pattern = PatternDTO(name="p", summary="p", mechanism="p",
                         case_links=[PatternCaseLink(case_id=source)])
    repo.save_pattern(pattern)
    with pytest.raises(ValueError, match="pattern"):
        apply_feedback(repo, FeedbackDTO(target_type="case", target_id=target,
                                         operation="merge_cases", payload={"case_id": source}))
    assert len(repo.list_cases()) == 2
    assert repo.list_feedback() == []


def test_changed_action_claim_on_reextract_rolls_back_case_decision(tmp_path):
    from baseline.domain.models import ExtractionResult

    repo = SQLiteRepository(tmp_path / "db")
    doc1, _, _ = prepare(repo, "one", "2026-01")
    doc2, draft, claim = prepare(repo, "two", "2026-01")
    case_id = _build(repo, doc1)
    assert _build(repo, doc2) == case_id
    apply_feedback(repo, FeedbackDTO(target_type="case", target_id=case_id,
                                     operation="split_case", payload={"draft_ids": [draft.id]}))
    new_id = repo.list_case_drafts(doc2.id)[0].case_id
    claim.predicate = "不同谓词"
    with pytest.raises(ValueError, match="draft match is missing"):
        repo.save_extraction(ExtractionResult(document_id=doc2.id, claims=[claim], case_drafts=[draft]))
    assert repo.list_case_drafts(doc2.id)[0].case_id == new_id
    assert repo.list_claims(doc2.id)[0].predicate != "不同谓词"


def test_entity_correction_conflict_does_not_overwrite_manual_case_split(tmp_path):
    from baseline.domain.models import EntityDTO

    repo = SQLiteRepository(tmp_path / "db")
    doc1, _, _ = prepare(repo, "one", "2026-01")
    doc2, draft, _ = prepare(repo, "two", "2026-01")
    case_id = _build(repo, doc1)
    _build(repo, doc2)
    apply_feedback(repo, FeedbackDTO(target_type="case", target_id=case_id,
                                     operation="split_case", payload={"draft_ids": [draft.id]}))
    new_id = repo.list_case_drafts(doc2.id)[0].case_id
    claim = repo.list_claims(doc2.id)[0]
    entity = EntityDTO(name="其他公司", canonical_key="其他公司", kind="company")
    repo.save_entity(entity)
    claim.subject.entity_id = entity.id
    repo.save_claim(claim)
    with pytest.raises(ValueError, match="conflicts with case feedback"):
        build_for_document(repo, doc2.id)
    assert repo.list_case_drafts(doc2.id)[0].case_id == new_id
    assert repo.get_case(new_id).primary_entity_id != entity.id


def test_changed_draft_action_on_reextract_is_rejected(tmp_path):
    from baseline.domain.models import ExtractionResult

    repo = SQLiteRepository(tmp_path / "db")
    doc1, _, _ = prepare(repo, "one", "2026-01")
    doc2, draft, claim = prepare(repo, "two", "2026-01")
    case_id = _build(repo, doc1)
    _build(repo, doc2)
    apply_feedback(repo, FeedbackDTO(target_type="case", target_id=case_id,
                                     operation="split_case", payload={"draft_ids": [draft.id]}))
    changed = draft.model_copy(update={"action": "另一种行动"})
    with pytest.raises(ValueError, match="draft changed"):
        repo.save_extraction(ExtractionResult(document_id=doc2.id, claims=[claim], case_drafts=[changed]))
    assert repo.list_case_drafts(doc2.id)[0].draft.action == draft.action


def test_duplicate_feedback_id_rolls_back_case_and_bindings(tmp_path):
    repo = SQLiteRepository(tmp_path / "db")
    doc1, _, _ = prepare(repo, "one", "2025-01")
    doc2, _, _ = prepare(repo, "two", "2026-01")
    target, source = _build(repo, doc1), _build(repo, doc2)
    previous = FeedbackDTO(target_type="document", target_id=doc1.id,
                           operation="set_origin_group", payload={"origin_group_id": "one"})
    repo.save_feedback(previous)
    with pytest.raises(sqlite3.IntegrityError):
        apply_feedback(repo, FeedbackDTO(id=previous.id, target_type="case", target_id=target,
                                         operation="merge_cases", payload={"case_id": source}))
    assert repo.get_case(source).status == "active"
    assert repo.list_case_drafts(doc2.id)[0].case_id == source
    assert len(repo.list_cases()) == 2


@pytest.mark.parametrize("operation", ["exclude_case", "include_case", "mark_counterexample"])
def test_pattern_case_feedback_rejects_unrelated_case(tmp_path, operation):
    repo = SQLiteRepository(tmp_path / "db")
    doc1, _, _ = prepare(repo, "one", "2025-01")
    doc2, _, _ = prepare(repo, "two", "2026-01")
    member, unrelated = _build(repo, doc1), _build(repo, doc2)
    pattern = PatternDTO(name="p", summary="p", mechanism="p",
                         case_links=[PatternCaseLink(case_id=member)])
    repo.save_pattern(pattern)
    with pytest.raises(ValueError, match="not linked to pattern"):
        apply_feedback(repo, FeedbackDTO(target_type="pattern", target_id=pattern.id,
                                         operation=operation, payload={"case_id": unrelated}))
    assert repo.list_feedback() == []
