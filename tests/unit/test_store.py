from baseline.domain.models import ClaimDTO, DocumentDTO, EntityRef, Evidence, ExtractionResult


def document():
    text = "甲推出工具并提高价格。"
    return DocumentDTO(title="材料", raw_text=text, normalized_text=text, content_hash="hash-1")


def claim(doc_id, predicate, obj):
    return ClaimDTO(
        document_id=doc_id,
        subject=EntityRef(text="甲"),
        predicate=predicate,
        object=EntityRef(text=obj),
        evidence=Evidence(quote="甲推出工具并提高价格。", start=0, end=11),
    )


def test_database_initialization_is_idempotent_and_import_deduplicates(tmp_path):
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    first = db.save_document(document())
    db.initialize()
    duplicate = db.save_document(document())
    assert duplicate.id == first.id
    assert len(db.list_documents()) == 1


def test_reextract_preserves_each_claim_id_when_order_changes(tmp_path):
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    doc = db.save_document(document())
    initial = ExtractionResult(
        document_id=doc.id,
        claims=[claim(doc.id, "推出", "工具"), claim(doc.id, "提高", "价格")],
    )
    db.save_extraction(initial)
    before = {c.predicate: c.id for c in db.list_claims(doc.id)}
    rerun = ExtractionResult(
        document_id=doc.id,
        claims=[claim(doc.id, "提高", "价格"), claim(doc.id, "推出", "工具")],
    )
    db.save_extraction(rerun)
    after = {c.predicate: c.id for c in db.list_claims(doc.id)}
    assert before == after
    assert len(set(after.values())) == 2


def test_incorrect_quote_offsets_are_marked_for_review(tmp_path):
    from baseline.store.sqlite import SQLiteRepository

    db = SQLiteRepository(tmp_path / "baseline.sqlite3")
    doc = db.save_document(document())
    item = claim(doc.id, "推出", "工具")
    item.evidence.start = 1
    item.evidence.end = 10
    db.save_extraction(ExtractionResult(document_id=doc.id, claims=[item]))
    assert db.list_claims(doc.id)[0].review_state == "needs_review"
