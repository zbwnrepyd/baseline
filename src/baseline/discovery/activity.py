"""Compare completed discovery results after all human decisions have been replayed."""

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Literal

from baseline.domain.models import (
    DiscoveryRunDTO,
    PatternDTO,
    PatternMemberDTO,
    PatternRunChangeDTO,
    PatternSummaryDTO,
)


def _content(pattern: PatternDTO) -> dict:
    content = pattern.model_dump(mode="json", exclude={"version"})
    for field in ("conditions", "generated_tags", "case_links", "witnesses", "promotion_checks"):
        content[field] = sorted(
            content[field], key=lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True)
        )
    return content


def _member_ids(pattern: PatternDTO | None) -> set[str]:
    return {link.case_id for link in pattern.case_links if link.membership == "member"} if pattern else set()


def _change(
    pattern: PatternDTO, prior: PatternDTO | None, kind: Literal["new", "updated", "retired"],
    case_names: Mapping[str, str],
) -> PatternRunChangeDTO:
    old_content, new_content = _content(prior) if prior else {}, _content(pattern)
    old_members, new_members = _member_ids(prior), _member_ids(pattern)
    names = dict(case_names)
    for witness in sorted(pattern.witnesses, key=lambda item: item.subject_name, reverse=True):
        if witness.subject_name:
            names[witness.case_id] = witness.subject_name
    members = [PatternMemberDTO(case_id=case_id, subject_name=names.get(case_id, ""))
               for case_id in sorted(new_members)]
    old_outcomes = {link.case_id: link.outcome for link in prior.case_links} if prior else {}
    new_outcomes = {link.case_id: link.outcome for link in pattern.case_links}
    return PatternRunChangeDTO(
        kind=kind,
        pattern=PatternSummaryDTO(
            id=pattern.id, name=pattern.name,
            statement_text=pattern.statement.text if pattern.statement else None,
            actor=pattern.statement.actor if pattern.statement else None,
            subject_names=sorted({member.subject_name for member in members if member.subject_name}),
            status=pattern.status, evidence_level=pattern.evidence_level, case_count=len(new_members),
            stats=pattern.stats.model_copy(deep=True),
            promotion_checks=[check.model_copy(deep=True) for check in pattern.promotion_checks],
        ),
        previous_status=prior.status if prior else None,
        members=members,
        added_case_ids=sorted(new_members - old_members),
        removed_case_ids=sorted(old_members - new_members),
        outcome_changed_case_ids=sorted(
            case_id for case_id in old_outcomes.keys() & new_outcomes.keys()
            if old_outcomes[case_id] != new_outcomes[case_id]
        ),
        definition_changed=any(old_content.get(key) != new_content[key] for key in (
            "name", "summary", "mechanism", "conditions", "generated_tags", "statement",
        )),
        evidence_changed=any(old_content.get(key) != new_content[key] for key in (
            "witnesses", "evidence_level", "stats", "promotion_checks",
        )),
        promoted=prior is not None and prior.status == "candidate" and pattern.status == "active",
    )


def build_discovery_run(
    before: Mapping[str, PatternDTO], after: Mapping[str, PatternDTO], previous: DiscoveryRunDTO | None,
    *, mode: Literal["fixture", "live"], started_at: datetime, input_revision: int,
    pattern_ids: Sequence[str], case_names: Mapping[str, str],
) -> DiscoveryRunDTO:
    # Stored completed snapshots take precedence over intermediate needs_recompute rows.
    baseline = {**before, **(previous.snapshots if previous else {})}
    accepted_ids = set(pattern_ids)
    changes = []
    unchanged_count = 0
    for pattern_id, pattern in sorted(after.items()):
        prior = baseline.get(pattern_id)
        if pattern_id in accepted_ids:
            if prior is not None and _content(prior) == _content(pattern):
                unchanged_count += 1
                continue
            kind = "new" if prior is None else "updated"
        else:
            if prior is None or _content(prior) == _content(pattern):
                continue
            kind = "retired"
        changes.append(_change(pattern, prior, kind, case_names))
    return DiscoveryRunDTO(
        mode=mode, started_at=started_at, completed_at=datetime.now(UTC),
        input_revision=input_revision, pattern_ids=list(pattern_ids),
        new_count=sum(change.kind == "new" for change in changes),
        updated_count=sum(change.kind == "updated" for change in changes),
        retired_count=sum(change.kind == "retired" for change in changes),
        unchanged_count=unchanged_count, changes=changes,
        snapshots={pattern_id: pattern.model_copy(deep=True) for pattern_id, pattern in after.items()},
    )
