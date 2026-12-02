import json
import os
from base64 import b64decode
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import httpx

from baseline.domain.models import (
    DocumentDTO,
    FeedbackDTO,
    PatternStatement,
    SourceImportBatch,
    SourceImportItem,
)
from baseline.domain.ports import Repository


class LiveReviewer:
    """Review proposed groups using the explicitly configured compatible model."""

    def __init__(self, base_url: str, model: str, api_key: str = ""):
        self.base_url, self.model, self.api_key = base_url.rstrip("/"), model, api_key

    def review(self, cases):
        from baseline.discovery import ReviewResult

        prompt = (
            "根据action_claims中的三元组和原文引句，判断成员是否重复实施同一种具体做法。"
            "主体角色、动作、对象与条件必须一致可比较；同属AI/同一行业不等于同一模式。"
            "reported只表示报道，计划、否定、能力、公告不能升级成实际实施。"
            "不要根据常识补充获客、降本等机制或效果；没有机制证据时明确说明未知。"
            "不要把相关性当因果，不用‘主体’‘该公司’等占位词代替明确主体类型。"
            "仅返回 JSON 对象，包含 name、summary、mechanism 字符串，"
            "accepted 布尔值，conditions 和 tags 字符串数组。"
            "accepted为true时还必须包含statement:{actor,action,target,text}，"
            "actor是归纳的主体类型或有据的主体名称，action是具体做法，target可为null，"
            "text是一句原样包含actor和action字段内容的完整陈述，单独阅读即可理解谁对什么做了什么。"
            "supporting_claim_ids为{案例id:[行动Claim id]}，每个成员必须引用其自身action_claims"
            "中支持该陈述的Claim，不得引用上下文/结果或别的案例证据。"
            "任一成员不支持共同陈述时accepted=false，不强行写一个过宽标题包住所有案例。"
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
                            [{"id": case.id, "actor": case.subject_name,
                              "action_claims": [c.model_dump(mode="json") for c in case.action_claims],
                              "context_claims": [c.model_dump(mode="json") for c in case.context_claims]}
                             for case in cases], ensure_ascii=False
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
            statement=PatternStatement.model_validate(payload.get("statement")) if payload["accepted"] else None,
            supporting_claim_ids=payload.get("supporting_claim_ids", {}),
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
        if not text or not text.strip():
            raise ValueError("text is required")
        resolved_title = (title or "").strip()
        if not resolved_title:
            resolved_title = next(line.strip() for line in text.splitlines() if line.strip())[:40]
        return import_text(self.repository, resolved_title, text, source_url)

    def import_material(
        self,
        *,
        title: str | None = None,
        text: str | None = None,
        url: str | None = None,
        source_url: str | None = None,
        resolve_sources: bool = False,
        pdf_base64: str | None = None,
    ) -> DocumentDTO | SourceImportBatch:
        from baseline.ingest import import_article
        from baseline.ingest.provenance import research_sources
        from baseline.ingest.sources import (
            ResolvedSource,
            material_links,
            resolve_daily_sources,
            resolve_link,
            source_url_key,
        )

        pdf_links = ()
        if pdf_base64 is not None:
            from baseline.ingest.pdf import read_pdf

            if url:
                raise ValueError("请提交 PDF 或原文 URL。")
            try:
                data = b64decode(pdf_base64, validate=True)
            except ValueError as error:
                raise ValueError("PDF 数据格式无效。") from error
            pdf = read_pdf(data)
            pdf_links = pdf.links
            if not pdf.text and not (pdf_links and resolve_sources):
                raise ValueError("PDF 没有可提取的文字，请提供带文字层的版本或粘贴 OCR 文本。")
            title = title or pdf.title
            text = "\n\n".join(part for part in (pdf.text, text) if part) or "\n".join(pdf_links)

        if not resolve_sources or not text or not text.strip() or url:
            return self.import_document(title=title, text=text, url=url, source_url=source_url)

        library = self.repository.list_documents()
        sources = resolve_daily_sources(text) if pdf_base64 is None else None
        search_key = os.environ.get("BRAVE_SEARCH_API_KEY", "").strip()
        if sources is None:
            links = list(dict.fromkeys([
                *([source_url] if source_url else []), *pdf_links, *material_links(text),
            ]))
            with ThreadPoolExecutor(max_workers=8) as pool:
                sources = list(pool.map(resolve_link, links))
            research = bool(search_key or any(doc.source_url for doc in library))
        else:
            research = bool(search_key and any(source.error for source in sources))

        if research:
            try:
                model = live_configuration()
            except ValueError:
                sources.append(ResolvedSource("材料溯源", error="请配置 live 模型或补充原文链接。"))
            else:
                sources.extend(research_sources(
                    "\n\n".join(part for part in (title, text) if part), library, model, search_key,
                    [source.article for source in sources if source.article],
                ))
        if not sources:
            error = "没有可定位的公开原文。可补充名称、出处或原文链接。"
            if not search_key:
                error += "全网搜索可通过 BRAVE_SEARCH_API_KEY 启用。"
            sources.append(ResolvedSource(title or "材料溯源", error=error))

        existing: dict[str, list[DocumentDTO]] = defaultdict(list)
        for doc in library:
            if doc.source_url:
                existing[source_url_key(doc.source_url)].append(doc)
        items = []
        for source in sources:
            article = source.article
            if article is None:
                items.append(SourceImportItem(title=source.title, error=source.error))
                continue
            key = source_url_key(article.source_url)
            document = next((
                doc for doc in existing[key]
                if doc.normalized_text == article.text
                or (
                    doc.published_at is not None and doc.published_at == article.published_at
                    and doc.normalized_text.endswith(f"\n\n{article.text}")
                )
            ), None)
            if document is None:
                document = import_article(self.repository, article)
                existing[key].append(document)
            items.append(SourceImportItem(
                title=source.title, document_id=document.id,
                source_url=document.source_url, status=document.status,
                quote=source.quote, relation=source.relation,
            ))
        return SourceImportBatch(items=items)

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
            replay_upstream_feedback(self.repository, claim.document_id)
            resolve_document(self.repository, claim.document_id)
            build_for_document(self.repository, claim.document_id)
        elif feedback.operation == "set_origin_group":
            from baseline.cases import build_for_document

            build_for_document(self.repository, feedback.target_id)

    def process(self, document_id: str, mode: str, *, include_comment_starts: list[int] | None = None) -> dict:
        from baseline.cases import build_for_document
        from baseline.extract import FixtureExtractor, extract_document
        from baseline.extract.provider import CompatibleExtractor
        from baseline.resolve import resolve_document
        from baseline.review import replay_upstream_feedback

        document = self.repository.get_document(document_id)
        if document is None:
            raise LookupError(f"document not found: {document_id}")
        if mode == "fixture":
            from baseline.services.demo import demo_records

            extractor = FixtureExtractor({record.text: record.fixture for record in demo_records()})
        elif mode == "live":
            from baseline.ingest.cleaning import CLEANING_VERSION, segment_text

            base_url, model, api_key = live_configuration()
            document.source_segments = segment_text(document.normalized_text)
            document.cleaning_version = CLEANING_VERSION
            selected = set(include_comment_starts or [])
            available = {s.start for s in document.source_segments if s.kind == "comment" and s.speaker}
            if selected - available:
                raise ValueError("selected comments must identify attributed comment segments")
            self.repository.update_document(document)
            extractor = CompatibleExtractor(base_url=base_url, model=model, api_key=api_key,
                                            source_segments=document.source_segments,
                                            include_comment_starts=include_comment_starts,
                                            prompt_version="v5")
        else:
            raise ValueError("mode must be fixture or live")
        self.invalidate_patterns()
        result = extract_document(self.repository, document_id, extractor)
        document = self.repository.get_document(document_id)
        document.extraction_mode = mode
        self.repository.update_document(document)
        try:
            replay_upstream_feedback(self.repository, document_id)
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
        return discover(self.repository, embedder, reviewer, mode=mode)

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
