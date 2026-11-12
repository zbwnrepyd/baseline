"""Extraction orchestration and explicit fixture provider."""

from typing import Any

from baseline.domain.models import ExtractionResult
from baseline.domain.ports import Extractor, Repository


def extract_document(repo: Repository, document_id: str, extractor: Extractor) -> ExtractionResult:
    document = repo.get_document(document_id)
    if document is None:
        raise LookupError(f"document not found: {document_id}")
    try:
        result = extractor.extract(document.id, document.normalized_text)
        if result.document_id != document.id:
            raise ValueError("extractor returned a different document ID")
        repo.save_extraction(result)
    except Exception as exc:
        document.status = "failed"
        document.error = str(exc)
        repo.update_document(document)
        raise
    if result.origin_hint is not None:
        document.origin_hint = result.origin_hint
    if result.errors:
        document.status = "failed"
        document.error = "; ".join(
            f"segment {error.segment_index + 1}: {error.message}" for error in result.errors
        )
    else:
        document.status = "processed"
        document.error = None
    repo.update_document(document)
    return result


class FixtureExtractor:
    """Replay explicitly supplied simulated outputs keyed by full document text."""

    def __init__(self, fixtures: dict[str, dict[str, Any]]):
        self.fixtures = fixtures

    def extract(self, document_id: str, text: str) -> ExtractionResult:
        from baseline.extract.provider import assign_draft_ids, parse_result

        if text not in self.fixtures:
            raise ValueError("no fixture output configured for this document")
        return assign_draft_ids(
            parse_result(self.fixtures[text], document_id, text, "fixture", "fixture-v1")
        )
