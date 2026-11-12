from baseline.domain.models import FeedbackDTO
from baseline.domain.ports import Repository

OPERATIONS = {
    "exclude_case",
    "include_case",
    "rename_pattern",
    "retag_pattern",
    "mark_counterexample",
    "must_link",
    "cannot_link",
    "merge_patterns",
    "split_pattern",
}
ALIASES = {
    "rename": "rename_pattern",
    "retag": "retag_pattern",
    "mark_case_counterexample": "mark_counterexample",
    "mark_case_irrelevant": "exclude_case",
    "mark_case_support": "include_case",
}


def apply_feedback(repo: Repository, feedback: FeedbackDTO) -> None:
    """Append a validated human decision; discovery replays it on the next run."""
    feedback = feedback.model_copy(deep=True)
    feedback.operation = ALIASES.get(feedback.operation, feedback.operation)
    if feedback.operation not in OPERATIONS:
        raise ValueError(f"unsupported discovery feedback: {feedback.operation}")
    required = {
        "exclude_case": "case_id",
        "include_case": "case_id",
        "mark_counterexample": "case_id",
        "rename_pattern": "name",
        "retag_pattern": "tags",
        "must_link": "case_id",
        "cannot_link": "case_id",
        "merge_patterns": "pattern_id",
        "split_pattern": "case_ids",
    }[feedback.operation]
    if required not in feedback.payload or not feedback.payload[required]:
        raise ValueError(f"{feedback.operation} requires {required}")
    if feedback.operation in {"must_link", "cannot_link"}:
        if feedback.target_type != "case" or feedback.target_id == feedback.payload["case_id"]:
            raise ValueError("link feedback requires two distinct case IDs")
        if not repo.get_case(feedback.target_id) or not repo.get_case(feedback.payload["case_id"]):
            raise LookupError("link feedback refers to a missing case")
    elif feedback.target_type != "pattern" or not repo.get_pattern(feedback.target_id):
        raise LookupError("feedback refers to a missing pattern")
    if feedback.operation in {"split_pattern", "merge_patterns"}:
        pattern = repo.get_pattern(feedback.target_id)
        members = {link.case_id for link in pattern.case_links if link.membership == "member"}
        if feedback.operation == "split_pattern":
            selected = set(feedback.payload["case_ids"])
            if not selected < members or not selected:
                raise ValueError("split requires a nonempty proper subset of pattern members")
            feedback.payload["left_case_ids"] = sorted(selected)
            feedback.payload["right_case_ids"] = sorted(members - selected)
        else:
            other = repo.get_pattern(feedback.payload["pattern_id"])
            if not other or other.id == pattern.id:
                raise ValueError("merge requires a different existing pattern")
            feedback.payload["left_case_ids"] = sorted(members)
            feedback.payload["right_case_ids"] = sorted(
                link.case_id for link in other.case_links if link.membership == "member"
            )
    repo.save_feedback(feedback)
