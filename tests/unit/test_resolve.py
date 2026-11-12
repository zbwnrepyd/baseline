from test_cases import prepare

from baseline.domain.models import DocumentDTO, EntityDTO, FeedbackDTO
from baseline.store.sqlite import SQLiteRepository


def test_entity_names_normalize_and_ambiguous_names_do_not_create_cases(tmp_path):
    from baseline.cases import build_for_document
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    repo.save_entity(EntityDTO(name="甲公司", canonical_key="甲公司", kind="company"))
    repo.save_entity(EntityDTO(name="甲公司", canonical_key="甲公司", kind="person"))
    doc, _, _ = prepare(repo, "one", "2026-01")
    resolve_document(repo, doc.id)
    assert build_for_document(repo, doc.id) == []


def test_source_group_feedback_is_replayed_and_unknown_remains_unknown(tmp_path):
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc = repo.save_document(DocumentDTO(title="one", raw_text="a", normalized_text="a", content_hash="a"))
    resolve_document(repo, doc.id)
    assert repo.get_document(doc.id).origin_group_id is None
    repo.save_feedback(FeedbackDTO(target_type="document", target_id=doc.id,
                                   operation="set_origin_group", payload={"origin_group_id": "source"}))
    resolve_document(repo, doc.id)
    assert repo.get_document(doc.id).origin_group_id == "source"


def test_unverified_origin_hints_remain_candidates(tmp_path):
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    docs = [repo.save_document(DocumentDTO(title=str(i), raw_text=str(i), normalized_text=str(i),
                                           content_hash=str(i), origin_hint=hint))
            for i, hint in enumerate(("Source A", "Source B"))]
    for doc in docs:
        resolve_document(repo, doc.id)
    for doc in docs:
        stored = repo.get_document(doc.id)
        assert stored.origin_hint == doc.origin_hint
        assert stored.origin_group_id is None


def test_explicit_origin_group_survives_resolution_with_hint(tmp_path):
    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    doc = repo.save_document(DocumentDTO(title="one", raw_text="a", normalized_text="a",
                                         content_hash="a", origin_hint="unverified",
                                         origin_group_id="verified"))
    resolve_document(repo, doc.id)
    assert repo.get_document(doc.id).origin_group_id == "verified"


def test_previous_automatically_derived_origin_is_removed(tmp_path):
    from uuid import NAMESPACE_URL, uuid5

    from baseline.resolve import resolve_document

    repo = SQLiteRepository(tmp_path / "db")
    legacy_id = str(uuid5(NAMESPACE_URL, "baseline:origin:unverified"))
    doc = repo.save_document(DocumentDTO(title="one", raw_text="a", normalized_text="a",
                                         content_hash="a", origin_hint="Unverified",
                                         origin_group_id=legacy_id))
    resolve_document(repo, doc.id)
    assert repo.get_document(doc.id).origin_group_id is None
