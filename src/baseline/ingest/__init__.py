"""Document import adapters."""

import csv
import hashlib
import io
from urllib.parse import urlparse

import httpx
import trafilatura

from baseline.domain.models import ClaimDTO, DocumentDTO, ExtractionResult
from baseline.domain.ports import Repository
from baseline.ingest.cleaning import CLEANING_VERSION, segment_text


def _make_document(title: str, text: str, source_url: str | None = None) -> DocumentDTO:
    if not title.strip() or not text.strip():
        raise ValueError("title and text are required")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return DocumentDTO(
        title=title,
        raw_text=text,
        normalized_text=normalized,
        content_hash=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
        source_url=source_url,
        source_kind="url" if source_url else "text",
        source_segments=segment_text(normalized),
        cleaning_version=CLEANING_VERSION,
    )


def import_text(
    repo: Repository, title: str, text: str, source_url: str | None = None
) -> DocumentDTO:
    return repo.save_document(_make_document(title, text, source_url))


def import_url(repo: Repository, url: str) -> DocumentDTO:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("a valid HTTP(S) URL is required")
    response = httpx.get(url, follow_redirects=True, timeout=30)
    response.raise_for_status()
    metadata = trafilatura.extract_metadata(response.text)
    text = trafilatura.extract(response.text, include_comments=False, include_tables=True)
    if not text or not text.strip():
        raise ValueError("could not extract article text from URL")
    title = metadata.title if metadata and metadata.title else url
    return import_text(repo, title, text, url)


def import_csv(repo: Repository, title: str, text: str, mapping: dict[str, str]) -> DocumentDTO:
    required = {"subject", "metric", "value"}
    if not required <= mapping.keys():
        raise ValueError("CSV mapping requires subject, metric and value")
    if not text.strip():
        raise ValueError("CSV text is empty")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = io.StringIO(normalized, newline="").readlines()
    reader = csv.DictReader(io.StringIO(normalized, newline=""))
    if not reader.fieldnames or not set(mapping.values()) <= set(reader.fieldnames):
        raise ValueError("CSV mapping refers to missing columns")
    claims = []
    previous_line = reader.line_num
    for row in reader:
        start = sum(map(len, lines[:previous_line]))
        end = sum(map(len, lines[: reader.line_num]))
        quote = normalized[start:end].rstrip("\n")
        previous_line = reader.line_num
        values = {key: (row.get(column) or "").strip() for key, column in mapping.items()}
        if not all(values.get(key) for key in required):
            raise ValueError("each CSV row requires subject, metric and value")
        qualifiers = {key: value for key, value in values.items() if key != "subject" and value}
        claims.append(
            ClaimDTO.model_validate(
                {
                    "document_id": "pending",
                    "subject": {"text": values["subject"]},
                    "predicate": "报告" + values["metric"],
                    "object": {"text": values["value"]},
                    "claim_kind": "metric",
                    "qualifiers": qualifiers,
                    "evidence": {"quote": quote, "start": start, "end": start + len(quote)},
                }
            )
        )
    if not claims:
        raise ValueError("CSV contains no data rows")
    candidate = _make_document(title, text)
    doc = repo.save_document(candidate)
    if doc.id != candidate.id:
        return doc
    for claim in claims:
        claim.document_id = doc.id
    repo.save_extraction(ExtractionResult(document_id=doc.id, extractor_id="csv", claims=claims))
    doc.status = "processed"
    doc.error = None
    repo.update_document(doc)
    return doc
