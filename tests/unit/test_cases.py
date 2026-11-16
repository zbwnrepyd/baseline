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
                     event_status="actual",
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


def test_link_entity_updates_bound_case_subject_and_preserves_claim_links(tmp_path):
    from baseline.cases import build_for_document
    from baseline.domain.models import EntityDTO, FeedbackDTO
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, _, _ = prepare(repo, "one", "2026-01", origin="source")
    resolve_document(repo, doc.id)
    case_id = build_for_document(repo, doc.id)[0]
    claim_id = repo.list_claims(doc.id)[0].id
    target = EntityDTO(name="正确公司", canonical_key="正确公司", kind="company")
    repo.save_entity(target)
    repo.save_feedback(FeedbackDTO(target_type="claim", target_id=claim_id,
                                   operation="link_entity", payload={"entity_id": target.id}))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == [case_id]
    case = repo.get_case(case_id)
    assert case.primary_entity_id == target.id
    assert case.subject_name == target.name
    assert case.action_claim_ids == [claim_id]
    assert case.source_origin_ids == ["source"]


def test_link_entity_separates_one_document_from_multi_subject_case(tmp_path):
    from baseline.cases import build_for_document
    from baseline.domain.models import EntityDTO, FeedbackDTO
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    docs = [prepare(repo, name, "2026-01", origin=name)[0] for name in ("one", "two")]
    for doc in docs:
        resolve_document(repo, doc.id)
    old_id = build_for_document(repo, docs[0].id)[0]
    assert build_for_document(repo, docs[1].id) == [old_id]
    claim_ids = [repo.list_claims(doc.id)[0].id for doc in docs]
    target = EntityDTO(name="正确公司", canonical_key="正确公司", kind="company")
    repo.save_entity(target)
    repo.save_feedback(FeedbackDTO(target_type="claim", target_id=claim_ids[1],
                                   operation="link_entity", payload={"entity_id": target.id}))
    resolve_document(repo, docs[1].id)
    new_id = build_for_document(repo, docs[1].id)[0]
    assert new_id != old_id
    assert repo.get_case(old_id).action_claim_ids == [claim_ids[0]]
    assert repo.get_case(old_id).source_origin_ids == ["one"]
    assert repo.get_case(new_id).primary_entity_id == target.id
    assert repo.get_case(new_id).action_claim_ids == [claim_ids[1]]
    assert repo.get_case(new_id).source_origin_ids == ["two"]
    assert build_for_document(repo, docs[1].id) == [new_id]


def test_splitting_subject_recomputes_original_case_from_remaining_drafts(tmp_path):
    from baseline.cases import build_for_document
    from baseline.domain.models import EntityDTO, FeedbackDTO
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    docs = []
    for title, context in (("one", "第一篇背景"), ("two", "第二篇背景")):
        doc, draft, claim = prepare(repo, title, "2026-01", origin=title)
        draft.context = context
        repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
        resolve_document(repo, doc.id)
        docs.append(doc)
    original_id = build_for_document(repo, docs[0].id)[0]
    assert build_for_document(repo, docs[1].id) == [original_id]
    assert repo.get_case(original_id).context == "第二篇背景"

    target = EntityDTO(name="新主体", canonical_key="新主体", kind="company")
    repo.save_entity(target)
    claim_id = repo.list_claims(docs[1].id)[0].id
    repo.save_feedback(FeedbackDTO(
        target_type="claim", target_id=claim_id, operation="link_entity",
        payload={"entity_id": target.id, "role": "subject"},
    ))
    resolve_document(repo, docs[1].id)
    new_id = build_for_document(repo, docs[1].id)[0]

    assert new_id != original_id
    original = repo.get_case(original_id)
    assert original.context == "第一篇背景"
    assert original.action_claim_ids == [repo.list_claims(docs[0].id)[0].id]
    assert original.source_origin_ids == ["one"]


def test_shared_case_retires_when_all_action_drafts_become_forecasts(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    items = [prepare(repo, title, "2026-01", origin=title) for title in ("one", "two")]
    for doc, _, _ in items:
        resolve_document(repo, doc.id)
    case_id = build_for_document(repo, items[0][0].id)[0]
    assert build_for_document(repo, items[1][0].id) == [case_id]

    for index, (doc, draft, claim) in enumerate(items):
        claim.modality = "forecast"
        repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
        resolve_document(repo, doc.id)
        assert build_for_document(repo, doc.id) == []
        if index == 0:
            assert repo.get_case(case_id).status == "active"
            assert repo.get_case(case_id).source_origin_ids == ["two"]

    assert repo.get_case(case_id).status == "superseded"
    assert case_id not in {case.id for case in repo.list_cases()}


def test_action_restored_after_forecast_reuses_original_case_id(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", "2026-01")
    resolve_document(repo, doc.id)
    case_id = build_for_document(repo, doc.id)[0]
    claim.modality = "forecast"
    forecast_draft = draft.model_copy(update={"id": "forecast-draft"})
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[forecast_draft]))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == []
    assert repo.get_case(case_id).status == "superseded"

    claim.modality = "reported"
    restored_draft = draft.model_copy(update={"id": "restored-draft"})
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[restored_draft]))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == [case_id]
    assert repo.get_case(case_id).status == "active"


def test_entity_correction_survives_reextraction(tmp_path):
    from baseline.cases import build_for_document
    from baseline.domain.models import EntityDTO, FeedbackDTO
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", "2026-01")
    resolve_document(repo, doc.id)
    case_id = build_for_document(repo, doc.id)[0]
    claim_id = repo.list_claims(doc.id)[0].id
    target = EntityDTO(name="正确公司", canonical_key="正确公司", kind="company")
    repo.save_entity(target)
    repo.save_feedback(FeedbackDTO(target_type="claim", target_id=claim_id,
                                   operation="link_entity", payload={"entity_id": target.id}))
    resolve_document(repo, doc.id)
    build_for_document(repo, doc.id)
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim],
                                          case_drafts=[draft.model_copy(update={"id": "new"})]))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == [case_id]
    assert repo.get_case(case_id).primary_entity_id == target.id
    assert repo.get_case(case_id).action_claim_ids == [claim_id]


def test_case_uses_resolved_subject_while_preserving_pronoun_evidence(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", None, quote="他们推出免费工具。")
    claim.subject = EntityRef.model_validate({"text": "他们", "resolved_name": "甲公司"})
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    case_id = build_for_document(repo, doc.id)[0]
    case = repo.get_case(case_id)
    assert case.subject_name == "甲公司"
    assert repo.get_claim(case.action_claim_ids[0]).subject.text == "他们"
    assert repo.get_claim(case.action_claim_ids[0]).evidence.quote == "他们推出免费工具。"


def test_reextraction_fills_missing_case_fields_without_changing_case_id(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", "2026-01")
    resolve_document(repo, doc.id)
    before = build_for_document(repo, doc.id)
    draft.context = "早期软件团队"
    draft.target = "开发者"
    draft.mechanism_text = "工具使用者可能成为产品用户"
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == before
    case = repo.get_case(before[0])
    assert case.context == draft.context
    assert case.target == draft.target
    assert case.mechanism_text == draft.mechanism_text


def test_subject_feedback_updates_a_built_case_and_survives_reextraction(tmp_path):
    from baseline.cases import build_for_document
    from baseline.domain.models import FeedbackDTO
    from baseline.resolve import resolve_document
    from baseline.review import replay_upstream_feedback
    from baseline.services.commands import CommandService

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", None, quote="他们推出免费工具。")
    claim.subject = EntityRef(text="他们", resolved_name="甲公司")
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    case_id = build_for_document(repo, doc.id)[0]
    claim_id = repo.list_claims(doc.id)[0].id
    CommandService(repo).record_feedback(FeedbackDTO(
        target_type="claim", target_id=claim_id, operation="correct_claim",
        payload={"changes": {"subject": {"text": "他们", "resolved_name": "乙公司"}}},
    ))
    assert repo.get_case(case_id).subject_name == "乙公司"
    claim.predicate = "发布"
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim],
                                          case_drafts=[draft.model_copy(update={"id": "new"})]))
    replay_upstream_feedback(repo)
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == [case_id]
    assert repo.get_case(case_id).subject_name == "乙公司"


def test_reextraction_retires_cases_without_any_current_draft(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    text = "甲公司推出免费工具。甲公司上线付费服务。"
    doc, draft, claim = prepare(repo, "one", None, quote=text)
    other, _, _ = prepare(repo, "other", None)
    for item in (doc, other):
        resolve_document(repo, item.id)
    old_id = build_for_document(repo, doc.id)[0]
    other_id = build_for_document(repo, other.id)[0]
    quote = "甲公司上线付费服务。"
    claim.predicate = "上线"
    claim.object.text = "付费服务"
    claim.evidence = Evidence(quote=quote, start=text.index(quote), end=len(text))
    draft = draft.model_copy(update={"id": "replacement", "action": "上线付费服务",
                                     "pattern_text": "上线付费服务"})
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    new_id = build_for_document(repo, doc.id)[0]
    assert new_id != old_id
    assert {case.id for case in repo.list_cases()} == {new_id, other_id}
    assert repo.get_case(old_id).status == "superseded"


def test_same_draft_id_retains_case_history_when_subject_needs_correction(tmp_path):
    from baseline.cases import build_for_document
    from baseline.domain.models import FeedbackDTO
    from baseline.resolve import resolve_document
    from baseline.services.commands import CommandService

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", None, quote="他们推出免费工具。")
    claim.subject = EntityRef(text="他们", resolved_name="甲公司")
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    case_id = build_for_document(repo, doc.id)[0]
    claim.subject = EntityRef(text="他们")
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == []
    assert repo.list_cases() == []
    assert repo.get_case(case_id).status == "superseded"
    current = repo.list_claims(doc.id)[0]
    CommandService(repo).record_feedback(FeedbackDTO(
        target_type="claim", target_id=current.id, operation="correct_claim",
        payload={"changes": {"subject": {"text": "他们", "resolved_name": "甲公司"},
                              "review_state": "auto"}},
    ))
    assert [case.id for case in repo.list_cases()] == [case_id]


def test_reextraction_refreshes_existing_case_fields(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc, draft, claim = prepare(repo, "one", "2026-01")
    draft.context, draft.target = "旧背景", "旧目标"
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    case_id = build_for_document(repo, doc.id)[0]
    draft.context, draft.target, draft.action = "新背景", None, "推出免费工具服务"
    repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == [case_id]
    case = repo.get_case(case_id)
    assert (case.context, case.target, case.action) == ("新背景", None, "推出免费工具服务")


def test_reextraction_preserves_other_document_fields_and_evidence(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    one, draft, claim = prepare(repo, "one", "2026-01", origin="one")
    two, other_draft, other_claim = prepare(repo, "two", "2026-01", origin="two")
    other_draft.target = "开发者"
    repo.save_extraction(ExtractionResult(document_id=two.id, claims=[other_claim], case_drafts=[other_draft]))
    for doc in (one, two):
        resolve_document(repo, doc.id)
    case_id = build_for_document(repo, one.id)[0]
    assert build_for_document(repo, two.id) == [case_id]
    draft.context = "更新背景"
    repo.save_extraction(ExtractionResult(document_id=one.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, one.id)
    assert build_for_document(repo, one.id) == [case_id]
    case = repo.get_case(case_id)
    assert case.context == "更新背景"
    assert case.target == "开发者"
    assert len(case.action_claim_ids) == 2
    assert case.source_origin_ids == ["one", "two"]


def test_forecast_opinion_and_hypothesis_are_not_case_actions(tmp_path):
    from baseline.cases import build_for_document, unbuilt_cases
    from baseline.resolve import resolve_document

    for modality in ("forecast", "opinion", "hypothesis"):
        repo = SQLiteRepository(tmp_path / modality)
        doc, draft, claim = prepare(repo, modality, "2026-01")
        claim.modality = modality
        repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim], case_drafts=[draft]))
        resolve_document(repo, doc.id)
        assert build_for_document(repo, doc.id) == []
        assert unbuilt_cases(repo, doc.id)[0].reason
        assert len(repo.list_claims(doc.id)) == 1


def test_reextracting_one_shared_case_as_forecast_removes_its_action_evidence(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    one, draft, claim = prepare(repo, "one", "2026-01", origin="one")
    two, _, _ = prepare(repo, "two", "2026-01", origin="two")
    for doc in (one, two):
        resolve_document(repo, doc.id)
    case_id = build_for_document(repo, one.id)[0]
    assert build_for_document(repo, two.id) == [case_id]
    claim.modality = "forecast"
    repo.save_extraction(ExtractionResult(document_id=one.id, claims=[claim], case_drafts=[draft]))
    resolve_document(repo, one.id)
    assert build_for_document(repo, one.id) == []
    case = repo.get_case(case_id)
    assert case.action_claim_ids == [repo.list_claims(two.id)[0].id]
    assert case.source_origin_ids == ["two"]
