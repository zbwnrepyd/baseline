import httpx
import pytest

from baseline.ingest import import_csv, import_text, import_url
from baseline.store.sqlite import SQLiteRepository


@pytest.fixture
def repo(tmp_path):
    return SQLiteRepository(tmp_path / "db.sqlite")


def test_import_text_preserves_original_and_deduplicates_content(repo):
    first = import_text(repo, "标题", "甲\r\n推出工具")
    second = import_text(repo, "另一标题", "甲\n推出工具")
    assert first.id == second.id
    assert first.raw_text == "甲\r\n推出工具"
    assert first.normalized_text == "甲\n推出工具"


def test_import_url_extracts_article(repo, monkeypatch):
    html = (
        "<html><head><title>报道</title></head><body><article><p>"
        + "甲推出工具。" * 30
        + "</p></article></body></html>"
    )
    monkeypatch.setattr(
        "baseline.ingest.sources.httpx.get",
        lambda *a, **k: httpx.Response(200, text=html, request=httpx.Request("GET", a[0])),
    )
    doc = import_url(repo, "https://example.test/article")
    assert "甲推出工具" in doc.raw_text
    assert doc.source_url == "https://example.test/article"


def test_csv_column_mapping_preserves_metric_scope_and_evidence(repo):
    text = "company,metric,value,unit,period,definition\n甲,MRR,8000,USD/month,2026-09,subscription revenue\n"
    doc = import_csv(
        repo,
        "收入",
        text,
        {
            "subject": "company",
            "metric": "metric",
            "value": "value",
            "unit": "unit",
            "period": "period",
            "definition": "definition",
        },
    )
    claim = repo.list_claims(doc.id)[0]
    assert claim.claim_kind == "metric"
    assert claim.qualifiers == {
        "metric": "MRR",
        "value": "8000",
        "unit": "USD/month",
        "period": "2026-09",
        "definition": "subscription revenue",
    }
    assert doc.normalized_text[claim.evidence.start : claim.evidence.end] == claim.evidence.quote


def test_csv_reimport_preserves_existing_claims_and_case_drafts(repo):
    from baseline.extract import FixtureExtractor, extract_document

    text = "company,metric,value\n甲,MRR,8000\n"
    doc = import_text(repo, "数据", text)
    fixture = {
        "claims": [
            {
                "subject": {"text": "甲"},
                "predicate": "报告",
                "object": {"text": "8000"},
                "evidence": {"quote": "甲,MRR,8000"},
            }
        ],
        "case_drafts": [
            {
                "subject_text": "甲",
                "action": "报告",
                "claim_refs": [{"claim_index": 0, "role": "action"}],
            }
        ],
    }
    extract_document(repo, doc.id, FixtureExtractor({text: fixture}))
    old_claims = repo.list_claims(doc.id)
    old_drafts = repo.list_case_drafts(doc.id)
    existing = import_csv(
        repo, "数据", text, {"subject": "company", "metric": "metric", "value": "value"}
    )
    assert existing.id == doc.id
    assert repo.list_claims(doc.id) == old_claims
    assert repo.list_case_drafts(doc.id) == old_drafts


def test_csv_unicode_line_separator_stays_in_row(repo):
    text = "subject,metric,value\nA,MRR,1\u2028x\nB,MRR,2\n"
    doc = import_csv(
        repo, "数据", text, {"subject": "subject", "metric": "metric", "value": "value"}
    )
    first, second = repo.list_claims(doc.id)
    assert first.evidence.quote == "A,MRR,1\u2028x"
    assert second.evidence.quote == "B,MRR,2"
    assert doc.normalized_text[second.evidence.start : second.evidence.end] == "B,MRR,2"
