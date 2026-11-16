import pytest

from baseline.domain.models import CaseDTO, ExtractionResult


def test_demo_records_are_distinct_traceable_fixtures():
    from baseline.services.demo import demo_records

    records = demo_records()
    assert len(records) >= 4
    assert len({record.text for record in records}) == len(records)
    assert len({record.origin_group_id for record in records}) == len(records)
    subjects = set()
    for index, record in enumerate(records):
        fixture = record.fixture
        payload = {**fixture, "document_id": f"document-{index}"}
        payload["claims"] = [
            {
                **claim,
                "document_id": payload["document_id"],
                "evidence": {
                    "quote": claim["evidence"]["quote"],
                    "start": record.text.index(claim["evidence"]["quote"]),
                    "end": record.text.index(claim["evidence"]["quote"])
                    + len(claim["evidence"]["quote"]),
                },
            }
            for claim in fixture["claims"]
        ]
        result = ExtractionResult.model_validate(payload)
        assert result.case_drafts
        assert all(claim.review_state == "auto" for claim in result.claims)
        assert all(record.text.count(claim.evidence.quote) == 1 for claim in result.claims)
        subjects.update(draft.subject_text for draft in result.case_drafts)
    assert len(subjects) >= 4


def test_demo_vectors_known_and_unknown_text_rejected():
    from baseline.services.demo import DemoEmbedder, demo_records

    texts = [f"主体类型：company\n动作：发布\n对象：{record.fixture['claims'][0]['object']['text']}"
             for record in demo_records()]
    embedder = DemoEmbedder()
    vectors = embedder.encode(texts)
    assert len(vectors) == len(texts)
    assert len({tuple(vector) for vector in vectors}) == 1
    assert embedder.encode(texts) == vectors
    with pytest.raises(ValueError, match="fixture"):
        embedder.encode(["未知文本"])


def test_demo_reviewer_explicitly_labels_simulation():
    from baseline.services.demo import DemoReviewer, demo_records

    pattern_text = demo_records()[0].fixture["case_drafts"][0]["pattern_text"]
    result = DemoReviewer().review(
        [CaseDTO(primary_entity_id="fictional", subject_name="云杉盒子", action="展示", pattern_text=pattern_text)]
    )
    assert result.accepted
    assert "演示" in result.name
    assert "演示" in result.summary
