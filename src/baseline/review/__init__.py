from baseline.domain.models import ClaimDTO, FeedbackDTO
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

UPSTREAM_OPERATIONS = {"correct_claim", "link_entity", "set_origin_group"}
CLAIM_FIELDS = {
    "subject",
    "predicate",
    "object",
    "claim_kind",
    "modality",
    "event_status",
    "event_time",
    "qualifiers",
    "causal_relation",
    "evidence",
    "review_state",
}


def _prepare_upstream(repo: Repository, feedback: FeedbackDTO):
    if feedback.operation == "set_origin_group":
        if feedback.target_type != "document" or "origin_group_id" not in feedback.payload:
            raise ValueError("set_origin_group requires a document and origin_group_id")
        value = feedback.payload["origin_group_id"]
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError("origin_group_id must be a nonempty string or null")
        doc = repo.get_document(feedback.target_id)
        if doc is None:
            raise LookupError("document not found")
        doc.origin_group_id = value
        return doc

    if feedback.target_type != "claim":
        raise ValueError("claim feedback requires a claim target")
    claim = repo.get_claim(feedback.target_id)
    if claim is None:
        raise LookupError("claim not found")
    if feedback.operation == "link_entity":
        role = feedback.payload.get("role")
        entity_id = feedback.payload.get("entity_id")
        if role not in {"subject", "object"} or not isinstance(entity_id, str):
            raise ValueError("link_entity requires role and entity_id")
        if not any(entity.id == entity_id for entity in repo.list_entities()):
            raise LookupError("entity not found")
        getattr(claim, role).entity_id = entity_id
        return claim

    changes = feedback.payload.get("changes")
    if not isinstance(changes, dict) or not changes or set(changes) - CLAIM_FIELDS:
        raise ValueError("correct_claim requires supported fields in changes")
    data = claim.model_dump()
    data.update(changes)
    claim = ClaimDTO.model_validate(data)
    doc = repo.get_document(claim.document_id)
    evidence = claim.evidence
    if (
        doc is None
        or evidence.start is None
        or evidence.end is None
        or doc.normalized_text[evidence.start : evidence.end] != evidence.quote
    ):
        raise ValueError("corrected claim must retain an exact evidence quote")
    return claim


def _write_upstream(repo: Repository, feedback: FeedbackDTO, prepared) -> None:
    if feedback.operation == "set_origin_group":
        repo.update_document(prepared)
    else:
        repo.save_claim(prepared)


def replay_upstream_feedback(repo: Repository, document_id: str | None = None) -> None:
    """Reapply human edits after extraction and before downstream case construction."""
    resolved_ids = {}
    for feedback in sorted(repo.list_feedback(), key=lambda item: (item.created_at, item.id)):
        if feedback.operation in UPSTREAM_OPERATIONS:
            if document_id is not None:
                if feedback.target_type == "document":
                    if feedback.target_id != document_id:
                        continue
                elif feedback.target_type == "claim":
                    anchor = feedback.payload.get("_claim_anchor") or {}
                    old = repo.get_claim(feedback.target_id)
                    owner = anchor.get("document_id") or (old.document_id if old else None)
                    if owner != document_id:
                        continue
            if feedback.target_type == "claim":
                old_id = feedback.target_id
                if old_id not in resolved_ids:
                    anchor = feedback.payload.get("_claim_anchor")
                    old = repo.get_claim(old_id)
                    if old is None:
                        raise LookupError("feedback claim not found")
                    active = repo.list_claims(old.document_id)
                    match = next((item for item in active if item.id == old_id), None)
                    if match is None and anchor:
                        anchors = (anchor, _claim_anchor(old))
                        candidates = [item for item in active if _claim_anchor(item) in anchors]
                        if len(candidates) != 1:
                            raise ValueError(
                                "claim feedback match is missing or ambiguous; review required"
                            )
                        match = candidates[0]
                    if match is None:
                        raise ValueError("claim feedback has no active match; review required")
                    resolved_ids[old_id] = match.id
                feedback = feedback.model_copy(update={"target_id": resolved_ids[old_id]})
            prepared = _prepare_upstream(repo, feedback)
            _write_upstream(repo, feedback, prepared)


def _claim_anchor(claim: ClaimDTO) -> dict:
    return claim.feedback_anchor()


def apply_feedback(repo: Repository, feedback: FeedbackDTO) -> None:
    """Append a validated human decision; discovery replays it on the next run."""
    feedback = feedback.model_copy(deep=True)
    feedback.operation = ALIASES.get(feedback.operation, feedback.operation)
    if feedback.operation in {"merge_cases", "split_case"}:
        repo.apply_case_feedback(feedback)
        return
    if feedback.operation in UPSTREAM_OPERATIONS:
        prepared = _prepare_upstream(repo, feedback)
        if feedback.target_type == "claim":
            feedback.payload["_claim_anchor"] = _claim_anchor(repo.get_claim(feedback.target_id))
        repo.save_feedback(feedback)
        _write_upstream(repo, feedback, prepared)
        return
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
    if feedback.operation in {"exclude_case", "include_case", "mark_counterexample"}:
        pattern = repo.get_pattern(feedback.target_id)
        if not any(link.case_id == feedback.payload["case_id"] for link in pattern.case_links):
            raise ValueError("case is not linked to pattern")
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
