import json
import os

import httpx

from baseline.domain.models import DocumentDTO, FeedbackDTO
from baseline.domain.ports import Repository


class LiveReviewer:
    """Review proposed groups using the explicitly configured compatible model."""

    def __init__(self, base_url: str, model: str, api_key: str = ""):
        self.base_url, self.model, self.api_key = base_url.rstrip("/"), model, api_key

    def review(self, cases):
        from baseline.discovery import ReviewResult

        prompt = (
            "评估案例是否体现相同可观察行动模式。不要把相关性当因果。"
            "仅返回 JSON 对象，包含 name、summary、mechanism 字符串，"
            "accepted 布尔值，conditions 和 tags 字符串数组。"
        )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        response = httpx.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            timeout=90,
            json={
                "model": self.model,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": prompt},
                    {
                        "role": "user",
                        "content": json.dumps(
                            [case.model_dump(mode="json") for case in cases], ensure_ascii=False
                        ),
                    },
                ],
            },
        )
        response.raise_for_status()
        payload = json.loads(response.json()["choices"][0]["message"]["content"])
        if not isinstance(payload.get("accepted"), bool):
            raise TypeError("reviewer response requires a boolean accepted")
        for key in ("name", "summary", "mechanism"):
            if not isinstance(payload.get(key), str) or not payload[key].strip():
                raise ValueError(f"reviewer response requires {key}")
        for key in ("conditions", "tags"):
            if not isinstance(payload.get(key, []), list) or not all(
                isinstance(item, str) for item in payload.get(key, [])
            ):
                raise ValueError(f"reviewer response requires a string list for {key}")
        return ReviewResult(
            **{key: payload[key] for key in ("name", "summary", "mechanism", "accepted")},
            conditions=payload.get("conditions", []),
            tags=payload.get("tags", []),
        )


def live_configuration():
    base_url, model = os.environ.get("MODEL_BASE_URL", ""), os.environ.get("MODEL_NAME", "")
    if not base_url or not model:
        raise ValueError("live mode requires MODEL_BASE_URL and MODEL_NAME")
    return base_url, model, os.environ.get("MODEL_API_KEY", "")


class CommandService:
    def __init__(self, repository: Repository):
        self.repository = repository

    def import_document(
        self,
        *,
        title: str | None = None,
        text: str | None = None,
        url: str | None = None,
        source_url: str | None = None,
    ) -> DocumentDTO:
        from baseline.ingest import import_text, import_url

        if url:
            if text:
                raise ValueError("provide either text or a URL")
            return import_url(self.repository, url)
        if not title or not text:
            raise ValueError("title and text are required")
        return import_text(self.repository, title, text, source_url)

    def invalidate_patterns(self, pattern_ids: set[str] | None = None) -> None:
        for pattern in self.repository.list_patterns():
            if pattern.status in {"active", "candidate"} and (
                pattern_ids is None or pattern.id in pattern_ids
            ):
                pattern.status = "needs_recompute"
                pattern.version += 1
                self.repository.save_pattern(pattern)

    def record_feedback(self, feedback: FeedbackDTO) -> None:
        from baseline.review import apply_feedback

        apply_feedback(self.repository, feedback)
        if feedback.target_type == "pattern":
            affected = {feedback.target_id}
            other = feedback.payload.get("pattern_id")
            if isinstance(other, str):
                affected.add(other)
            self.invalidate_patterns(affected)
        else:
            self.invalidate_patterns()
        if feedback.target_type == "claim":
            from baseline.cases import build_for_document
            from baseline.resolve import resolve_document
            from baseline.review import replay_upstream_feedback

            claim = self.repository.get_claim(feedback.target_id)
            replay_upstream_feedback(self.repository)
            resolve_document(self.repository, claim.document_id)
            build_for_document(self.repository, claim.document_id)
        elif feedback.operation == "set_origin_group":
            from baseline.cases import build_for_document

            build_for_document(self.repository, feedback.target_id)

    def process(self, document_id: str, mode: str) -> dict:
        from baseline.cases import build_for_document
        from baseline.extract import FixtureExtractor, extract_document
        from baseline.extract.provider import CompatibleExtractor
        from baseline.resolve import resolve_document
        from baseline.review import replay_upstream_feedback

        if mode == "fixture":
            from baseline.services.demo import demo_records

            extractor = FixtureExtractor({record.text: record.fixture for record in demo_records()})
        elif mode == "live":
            base_url, model, api_key = live_configuration()
            extractor = CompatibleExtractor(base_url=base_url, model=model, api_key=api_key)
        else:
            raise ValueError("mode must be fixture or live")
        if self.repository.get_document(document_id) is None:
            raise LookupError(f"document not found: {document_id}")
        self.invalidate_patterns()
        result = extract_document(self.repository, document_id, extractor)
        document = self.repository.get_document(document_id)
        document.extraction_mode = mode
        self.repository.update_document(document)
        try:
            replay_upstream_feedback(self.repository)
            resolve_document(self.repository, document_id)
            build_for_document(self.repository, document_id)
        except Exception as exc:
            document = self.repository.get_document(document_id)
            document.status = "failed"
            document.error = str(exc)
            self.repository.update_document(document)
            raise
        from baseline.services.query import QueryService

        report = QueryService(self.repository).get_document_processing(document_id)
        return {
            **report.model_dump(),
            "mode": mode,
            "errors": [error.model_dump() for error in result.errors],
            "patterns_need_recompute": any(
                pattern.status == "needs_recompute" for pattern in self.repository.list_patterns()
            ),
        }

    def discover(self, mode: str) -> list[str]:
        from baseline.discovery import SentenceTransformerEmbedder, discover

        if mode == "fixture":
            from baseline.services.demo import DemoEmbedder, DemoReviewer

            embedder, reviewer = DemoEmbedder(), DemoReviewer()
        elif mode == "live":
            base_url, model, api_key = live_configuration()
            embedder, reviewer = (
                SentenceTransformerEmbedder(),
                LiveReviewer(base_url, model, api_key),
            )
        else:
            raise ValueError("mode must be fixture or live")
        return discover(self.repository, embedder, reviewer)

    def demo(self) -> dict:
        from baseline.services.demo import demo_records

        for record in demo_records():
            doc = self.import_document(
                title=record.title, text=record.text, source_url=record.source_url
            )
            doc.source_kind = "fixture"
            doc.origin_group_id = record.origin_group_id
            self.repository.update_document(doc)
            self.process(doc.id, "fixture")
        self.discover("fixture")
        patterns = self.repository.list_patterns()
        return {
            "mode": "fixture",
            "document_count": len(self.repository.list_documents()),
            "claim_count": len(self.repository.list_claims()),
            "case_count": len(self.repository.list_cases()),
            "pattern_count": len(patterns),
            "active_count": sum(pattern.status == "active" for pattern in patterns),
        }
