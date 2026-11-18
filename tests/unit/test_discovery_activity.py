from datetime import UTC, datetime

from baseline.domain.models import (
    PatternCaseLink,
    PatternDTO,
    PatternStatement,
    PatternStats,
    PatternWitness,
    PromotionCheck,
)


def pattern(pattern_id="p1", *, status="candidate", case_ids=("c1", "c2")):
    return PatternDTO(
        id=pattern_id, name="共同做法", summary="说明", mechanism="机制未知",
        status=status, conditions=["条件甲", "条件乙"], generated_tags=["标签甲", "标签乙"],
        statement=PatternStatement(actor="企业", action="推出工具", text="企业推出工具。"),
        case_links=[PatternCaseLink(case_id=case_id) for case_id in case_ids],
        witnesses=[PatternWitness(
            case_id=case_id, claim_id=f"claim-{case_id}", document_id=f"doc-{case_id}",
            subject_entity_id=f"entity-{case_id}", subject_name=f"主体-{case_id}",
            subject_kind="company", predicate="推出", object_text="工具", evidence_quote="推出工具",
        ) for case_id in case_ids],
        stats=PatternStats(distinct_primary_entities=len(case_ids)),
        promotion_checks=[
            PromotionCheck(key="entities", label="主体", passed=False, current=len(case_ids), required=3),
            PromotionCheck(key="origins", label="来源", passed=False, current=0, required=2),
        ],
    )


def build(before, after, previous=None, *, pattern_ids=None, case_names=None):
    from baseline.discovery.activity import build_discovery_run

    return build_discovery_run(
        before, after, previous, mode="fixture", started_at=datetime(2026, 11, 18, tzinfo=UTC),
        input_revision=12,
        pattern_ids=pattern_ids if pattern_ids is not None else sorted(
            pid for pid, value in after.items() if value.status in {"candidate", "active"}
        ),
        case_names=case_names or {},
    )


def test_new_patterns_are_recorded_once_and_identical_rerun_is_unchanged():
    current = pattern()
    first = build({}, {current.id: current})
    assert (first.new_count, first.updated_count, first.unchanged_count) == (1, 0, 0)
    assert first.changes[0].kind == "new"
    assert first.changes[0].added_case_ids == ["c1", "c2"]
    assert first.changes[0].members[0].subject_name == "主体-c1"
    second = build({current.id: current}, {current.id: current}, first)
    assert (second.new_count, second.updated_count, second.unchanged_count) == (0, 0, 1)
    assert second.changes == []
    assert first.id != second.id
    assert first.completed_at >= first.started_at


def test_first_recorded_run_uses_existing_patterns_as_baseline():
    existing = pattern()
    run = build({existing.id: existing}, {existing.id: existing})
    assert (run.new_count, run.updated_count, run.unchanged_count) == (0, 0, 1)


def test_reactivated_historical_identity_is_updated_instead_of_new():
    archived = pattern(status="archived")
    previous = build({archived.id: archived}, {archived.id: archived})
    restored = archived.model_copy(update={"status": "active", "version": 3})
    run = build({archived.id: archived}, {restored.id: restored}, previous)
    assert (run.new_count, run.updated_count, run.retired_count) == (0, 1, 0)
    assert run.changes[0].previous_status == "archived"
    assert not run.changes[0].promoted


def test_historical_identity_missing_from_previous_snapshot_is_not_new():
    archived = pattern(status="superseded")
    previous = build({}, {})
    restored = archived.model_copy(update={"status": "candidate"})
    run = build({archived.id: archived}, {restored.id: restored}, previous)
    assert (run.new_count, run.updated_count) == (0, 1)
    assert run.changes[0].previous_status == "superseded"


def test_version_invalidation_and_set_order_do_not_create_changes():
    original = pattern(status="active")
    previous = build({}, {original.id: original})
    invalidated = original.model_copy(update={"status": "needs_recompute", "version": 2})
    recalculated = original.model_copy(deep=True)
    recalculated.version = 3
    for field in ("conditions", "generated_tags", "case_links", "witnesses", "promotion_checks"):
        getattr(recalculated, field).reverse()
    run = build({original.id: invalidated}, {original.id: recalculated}, previous)
    assert (run.new_count, run.updated_count, run.unchanged_count) == (0, 0, 1)
    assert run.changes == []


def test_members_outcomes_and_promotion_are_independent_changes():
    original = pattern()
    previous = build({}, {original.id: original})
    revised = pattern(status="active", case_ids=("c2", "c3"))
    revised.case_links[0].outcome = "against_effect"
    revised.case_links.append(PatternCaseLink(case_id="c1", membership="excluded"))
    run = build({original.id: original}, {revised.id: revised}, previous)
    change = run.changes[0]
    assert (run.new_count, run.updated_count) == (0, 1)
    assert change.added_case_ids == ["c3"]
    assert change.removed_case_ids == ["c1"]
    assert change.outcome_changed_case_ids == ["c2"]
    assert change.promoted
    assert not change.definition_changed
    assert {member.case_id for member in change.members} == {"c2", "c3"}
    assert change.pattern.case_count == 2
    assert change.pattern.subject_names == ["主体-c2", "主体-c3"]


def test_outcome_change_keeps_member_count_and_does_not_promote():
    original = pattern()
    previous = build({}, {original.id: original})
    revised = original.model_copy(deep=True)
    revised.case_links[0].outcome = "against_effect"
    change = build({original.id: original}, {revised.id: revised}, previous).changes[0]
    assert change.outcome_changed_case_ids == ["c1"]
    assert change.added_case_ids == change.removed_case_ids == []
    assert change.pattern.case_count == 2
    assert not change.promoted


def test_final_human_name_and_evidence_changes_are_reported_separately():
    original = pattern()
    previous = build({}, {original.id: original})
    revised = original.model_copy(deep=True)
    revised.name = "人工确认的名称"
    revised.witnesses[0].evidence_quote = "修正后的连续原文"
    change = build({original.id: original}, {revised.id: revised}, previous).changes[0]
    assert change.definition_changed
    assert change.evidence_changed
    assert change.pattern.name == "人工确认的名称"


def test_successful_empty_result_records_retirement_without_repeating_archives():
    original = pattern(status="active")
    previous = build({}, {original.id: original})
    archived = original.model_copy(update={"status": "archived", "version": 2})
    retired = build({original.id: original}, {original.id: archived}, previous, pattern_ids=[])
    assert retired.pattern_ids == []
    assert (retired.new_count, retired.updated_count, retired.retired_count, retired.unchanged_count) == (0, 0, 1, 0)
    assert retired.changes[0].kind == "retired"
    assert retired.changes[0].previous_status == "active"
    repeated = build({archived.id: archived}, {archived.id: archived}, retired, pattern_ids=[])
    assert repeated.changes == []
    assert (repeated.new_count, repeated.updated_count, repeated.retired_count, repeated.unchanged_count) == (0, 0, 0, 0)
    assert build({}, {}).pattern_ids == []


def test_run_retains_its_own_member_names_and_pattern_snapshot():
    original = pattern()
    original.witnesses = []
    run = build({}, {original.id: original}, case_names={"c1": "甲公司", "c2": "乙公司"})
    original.name = "后来修改的名称"
    original.case_links.clear()
    assert run.snapshots[original.id].name == "共同做法"
    assert len(run.snapshots[original.id].case_links) == 2
    assert [member.subject_name for member in run.changes[0].members] == ["甲公司", "乙公司"]


def test_discovery_hook_records_final_feedback_then_unchanged_rerun(tmp_path):
    from baseline.domain.models import FeedbackDTO
    from baseline.services.commands import CommandService
    from baseline.store.sqlite import SQLiteRepository

    repo = SQLiteRepository(tmp_path / "activity.sqlite3")
    commands = CommandService(repo)
    commands.demo()
    first = repo.latest_discovery_run("fixture")
    assert first is not None
    assert first.new_count == 1
    pattern_id = first.pattern_ids[0]
    excluded_id = first.changes[0].members[0].case_id
    commands.record_feedback(FeedbackDTO(
        target_type="pattern", target_id=pattern_id, operation="exclude_case",
        payload={"case_id": excluded_id},
    ))
    commands.discover("fixture")
    updated = repo.latest_discovery_run("fixture")
    assert (updated.new_count, updated.updated_count) == (0, 1)
    assert updated.changes[0].removed_case_ids == [excluded_id]
    assert excluded_id not in {member.case_id for member in updated.changes[0].members}
    commands.discover("fixture")
    repeated = repo.latest_discovery_run("fixture")
    assert (repeated.new_count, repeated.updated_count, repeated.unchanged_count) == (0, 0, 1)


def test_discovery_hook_keeps_first_run_retirement_baseline_intact(tmp_path):
    from baseline.discovery import discover
    from baseline.services.demo import DemoEmbedder, DemoReviewer
    from baseline.store.sqlite import SQLiteRepository

    repo = SQLiteRepository(tmp_path / "retirement.sqlite3")
    existing = pattern(status="active", case_ids=())
    repo.save_pattern(existing)
    assert discover(repo, DemoEmbedder(), DemoReviewer()) == []
    run = repo.latest_discovery_run("fixture")
    assert run is not None
    assert run.retired_count == 1
    assert run.changes[0].previous_status == "active"
    assert run.snapshots[existing.id].status == "archived"


def test_discovery_hook_records_empty_success_and_keeps_modes_separate(tmp_path):
    from baseline.discovery import discover
    from baseline.services.demo import DemoEmbedder, DemoReviewer
    from baseline.store.sqlite import SQLiteRepository

    repo = SQLiteRepository(tmp_path / "empty.sqlite3")
    assert discover(repo, DemoEmbedder(), DemoReviewer()) == []
    fixture = repo.latest_discovery_run("fixture")
    assert fixture is not None
    assert fixture.pattern_ids == []
    assert repo.latest_discovery_run("live") is None
    assert discover(repo, DemoEmbedder(), DemoReviewer(), mode="live") == []
    assert repo.latest_discovery_run("live").mode == "live"
    assert repo.latest_discovery_run("fixture").id == fixture.id


def test_discovery_failure_does_not_replace_last_completed_run(tmp_path):
    import pytest

    from baseline.discovery import discover
    from baseline.services.commands import CommandService
    from baseline.services.demo import DemoEmbedder
    from baseline.store.sqlite import SQLiteRepository

    repo = SQLiteRepository(tmp_path / "failure.sqlite3")
    CommandService(repo).demo()
    previous = repo.latest_discovery_run("fixture")

    class FailingReviewer:
        def review(self, cases):
            raise ValueError("review failed")

    with pytest.raises(ValueError, match="review failed"):
        discover(repo, DemoEmbedder(), FailingReviewer())
    assert previous is not None
    assert repo.latest_discovery_run("fixture").id == previous.id
