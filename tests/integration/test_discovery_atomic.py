import sqlite3

import pytest

from baseline.discovery import ReviewResult, discover
from baseline.domain.models import FeedbackDTO, PatternCaseLink, PatternDTO, PatternStatement
from baseline.services.commands import CommandService
from baseline.store.sqlite import SQLiteRepository


class SeparateEmbedder:
    def encode(self, texts):
        return [[1.0, 0.0] if i < 2 else [0.0, 1.0] for i in range(len(texts))]


def grounded_result(cases):
    return ReviewResult(
        name="模式", summary="说明", mechanism="机制", accepted=True,
        statement=PatternStatement(actor="企业", action="发布免费工具", text="企业发布免费工具。"),
        supporting_claim_ids={case.id: case.action_claim_ids for case in cases},
    )


class FailSecondReview:
    def __init__(self):
        self.calls = 0

    def review(self, cases):
        self.calls += 1
        if self.calls == 2:
            raise ValueError("review failed")
        return grounded_result(cases)


def test_failed_review_leaves_previous_patterns_unchanged(tmp_path):
    repo = SQLiteRepository(tmp_path / "audit.sqlite3")
    CommandService(repo).demo()
    before = [pattern.model_dump() for pattern in repo.list_patterns()]
    with pytest.raises(ValueError, match="review failed"):
        discover(repo, SeparateEmbedder(), FailSecondReview())
    assert [pattern.model_dump() for pattern in repo.list_patterns()] == before


def test_bulk_pattern_write_rolls_back_all_rows_on_failure(tmp_path):
    repo = SQLiteRepository(tmp_path / "audit.sqlite3")
    existing = PatternDTO(id="old", name="原模式", summary="说明", mechanism="机制")
    repo.save_pattern(existing)
    updated = existing.model_copy(update={"name": "新名称", "version": 2})
    invalid = PatternDTO(
        id="new", name="新模式", summary="说明", mechanism="机制",
        case_links=[PatternCaseLink(case_id="missing")],
    )
    with pytest.raises(sqlite3.IntegrityError):
        repo.save_patterns([updated, invalid])
    assert repo.get_pattern("old") == existing
    assert repo.get_pattern("new") is None
    with sqlite3.connect(repo.path) as db:
        assert db.execute("SELECT COUNT(*) FROM pattern_versions WHERE pattern_id = 'old'").fetchone()[0] == 1


def test_feedback_during_review_cannot_be_overwritten_by_stale_discovery(tmp_path):
    repo = SQLiteRepository(tmp_path / "audit.sqlite3")
    commands = CommandService(repo)
    commands.demo()
    pattern = repo.list_patterns()[0]
    case_id = pattern.case_links[0].case_id

    class ReviewerWithConcurrentFeedback:
        def review(self, cases):
            commands.record_feedback(FeedbackDTO(
                target_type="pattern", target_id=pattern.id, operation="exclude_case",
                payload={"case_id": case_id},
            ))
            return grounded_result(cases)

    from baseline.services.demo import DemoEmbedder

    with pytest.raises(RuntimeError, match="changed.*discovery"):
        discover(repo, DemoEmbedder(), ReviewerWithConcurrentFeedback())
    assert repo.get_pattern(pattern.id).status == "needs_recompute"
    assert any(feedback.operation == "exclude_case" for feedback in repo.list_feedback())
