"""Resolve cited sources and extract their original article text."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from urllib.parse import SplitResult, unquote, unquote_plus, urljoin, urlsplit
from xml.etree import ElementTree

import httpx
import trafilatura
from lxml.html import HtmlElement
from trafilatura.utils import load_html

_FOUNDERLAND_SITEMAP = "https://www.founderland.ai/sitemap.xml"
_ENTRY = re.compile(r"^\s*(?:#{1,6}\s+)?\*{0,2}\d{1,3}\s*[｜|]\s*(\S.*?)\s*$")
_SOURCE = re.compile(r"^\s*(?:[-*]\s+)?\*{0,2}来源\*{0,2}\s*[：:]\*{0,2}\s*(.+?)\s*$")
_LINK = re.compile(r"https?://(?:[^\s\[\]()<>，。；]|\([^\s()]*\))+", re.IGNORECASE)
_FOUNDERLAND = re.compile(r"^founderland(?:\.ai)?(?=[\s，,。；;（(]|$)", re.IGNORECASE)
_SOURCE_DATE = re.compile(r"^\s*[，,（(]?\s*(\d{4})[-年](\d{1,2})[-月](\d{1,2})日?")
_WORDS = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class SourceArticle:
    title: str
    text: str
    source_url: str
    published_at: str | None = None


@dataclass(frozen=True)
class ResolvedSource:
    title: str
    article: SourceArticle | None = None
    error: str | None = None
    quote: str | None = None
    relation: Literal["support", "conflict", "context"] | None = None


def _web_url(url: str) -> SplitResult:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("a valid HTTP(S) URL is required")
    return parts


def _article_query(query: str) -> list[str]:
    return [
        parameter for parameter in query.split("&")
        if parameter and not unquote_plus(parameter.partition("=")[0]).lower().startswith("utm_")
    ]


def source_url_key(url: str) -> str:
    url = url.strip()
    try:
        parts = _web_url(url)
    except ValueError:
        return url
    parameters = sorted(_article_query(parts.query), key=lambda item: item.partition("=")[0])
    return parts._replace(
        netloc=parts.netloc.lower().removeprefix("www."),
        path=parts.path or "/",
        query="&".join(parameters),
        fragment="",
    ).geturl()


def _article_url(final_url: str, canonical: str | None) -> str:
    parts = _web_url(final_url)
    if canonical:
        try:
            candidate = _web_url(urljoin(final_url, canonical))
        except ValueError:
            candidate = None
        if (candidate and candidate.hostname.removeprefix("www.") == parts.hostname.removeprefix("www.")
                and (candidate.path.strip("/") or _article_query(candidate.query))):
            parts = candidate
    return parts._replace(query="&".join(_article_query(parts.query)), fragment="").geturl()


def _iso_day(value: str) -> str | None:
    try:
        return datetime.fromisoformat(value.strip()).date().isoformat()
    except ValueError:
        return None


def _published_day(tree: HtmlElement) -> str | None:
    explicit = tree.xpath(
        '//meta[@property="article:published_time" or @name="article:published_time"]/@content'
        ' | //*[@itemprop="datePublished"]/@content'
        ' | //time[@itemprop="datePublished"]/@datetime'
    )
    article_times = tree.xpath('//article//time[not(@itemprop="dateModified")]/@datetime')
    return next(
        (day for value in explicit + (article_times if len(article_times) == 1 else [])
         if (day := _iso_day(value))),
        None,
    )


def _get(url: str) -> httpx.Response:
    try:
        response = httpx.get(url, follow_redirects=True, timeout=30)
    except httpx.InvalidURL as error:
        raise ValueError("a valid HTTP(S) URL is required") from error
    response.raise_for_status()
    return response


def fetch_article(url: str) -> SourceArticle:
    _web_url(url)
    response = _get(url)
    if response.content.startswith(b"%PDF-"):
        from baseline.ingest.pdf import read_pdf

        pdf = read_pdf(response.content)
        if not pdf.text:
            raise ValueError("PDF 没有可提取的文字，请提供带文字层的版本。")
        return SourceArticle(pdf.title or url, pdf.text, _article_url(str(response.url), None))
    tree = load_html(response.text)
    if tree is None:
        raise ValueError("could not extract article text from URL")
    text = trafilatura.extract(tree, include_comments=False, include_tables=True)
    if not text or not text.strip():
        raise ValueError("could not extract article text from URL")

    headline = tree.xpath("normalize-space((//article//h1)[1])")
    if not headline:
        metadata = trafilatura.extract_metadata(tree)
        headline = metadata.title if metadata and metadata.title else url
    canonical = tree.xpath('string((//link[@rel="canonical"])[1]/@href)')
    return SourceArticle(
        title=headline,
        text=text,
        source_url=_article_url(str(response.url), canonical),
        published_at=_published_day(tree),
    )


def _error_message(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"原文请求失败（HTTP {error.response.status_code}）。"
    if isinstance(error, httpx.RequestError):
        return f"原文请求失败（{error}）。"
    return "无法读取原文正文，请检查来源链接。"


def material_links(text: str) -> list[str]:
    return list(dict.fromkeys(match[0].rstrip(",;") for match in _LINK.finditer(text)))


def resolve_link(url: str) -> ResolvedSource:
    try:
        article = fetch_article(url)
        return ResolvedSource(article.title, article=article)
    except (httpx.HTTPError, ValueError) as error:
        return ResolvedSource(url, error=_error_message(error))


def _daily_entries(text: str) -> list[tuple[str, str | None]]:
    entries = []
    title, source = None, None
    for line in text.splitlines():
        heading = _ENTRY.match(line)
        if heading:
            if title:
                entries.append((title, source))
            title, source = heading[1].removesuffix("**").strip(), None
        elif title and source is None and (citation := _SOURCE.match(line)):
            source = citation[1].removesuffix("**").strip()
    if title:
        entries.append((title, source))
    return entries


def _sitemap_articles() -> list[str]:
    root = ElementTree.fromstring(_get(_FOUNDERLAND_SITEMAP).content)
    articles = []
    for entry in root.findall("{*}url"):
        url = entry.findtext("{*}loc", default="").strip()
        parts = urlsplit(url)
        if (
            parts.scheme == "https" and parts.hostname in ("founderland.ai", "www.founderland.ai")
            and parts.path.startswith("/articles/")
        ):
            articles.append(url)
    return articles


def _words(value: str) -> list[str]:
    return _WORDS.findall(value.casefold())


def _founderland_article(
    title: str, publication: str, articles: list[str],
) -> SourceArticle:
    company = re.split(r"[：:]", title, maxsplit=1)[0]
    company_words = _words(company)
    candidates = (
        url for url in articles
        if company_words and _words(unquote(urlsplit(url).path.rsplit("/", 1)[-1]))[
            :len(company_words)
        ] == company_words
    )
    matches = {}
    fetch_error = None
    for url in candidates:
        try:
            article = fetch_article(url)
        except (httpx.HTTPError, ValueError) as error:
            fetch_error = error
            continue
        if (
            article.published_at == publication
            and _words(article.title)[:len(company_words)] == company_words
        ):
            matches[source_url_key(article.source_url)] = article
    if len(matches) == 1:
        return next(iter(matches.values()))
    if len(matches) > 1:
        raise ValueError("找到多篇同日同主体的 Founderland 报道，请补充原文链接。")
    if fetch_error:
        raise ValueError(f"{_error_message(fetch_error)} 请补充 Founderland 原文链接。")
    raise ValueError("未找到同日同主体的 Founderland 报道，请补充原文链接。")


def resolve_daily_sources(text: str) -> list[ResolvedSource] | None:
    entries = _daily_entries(text)
    if len(entries) < 2 or not any(source for _, source in entries):
        return None

    sitemap = []
    sitemap_error = None
    if any(source and _FOUNDERLAND.match(source) and not _LINK.search(source) for _, source in entries):
        try:
            sitemap = _sitemap_articles()
        except (ElementTree.ParseError, httpx.HTTPError, ValueError) as error:
            sitemap_error = error

    def resolve(entry: tuple[str, str | None]) -> ResolvedSource:
        title, source = entry
        if not source:
            return ResolvedSource(title, error="缺少来源，请补充原文链接。")
        if link := _LINK.search(source):
            try:
                return ResolvedSource(title, article=fetch_article(link[0]))
            except (httpx.HTTPError, ValueError) as error:
                return ResolvedSource(title, error=_error_message(error))
        publisher = _FOUNDERLAND.match(source)
        if not publisher:
            return ResolvedSource(title, error=f"无法定位来源「{source}」，请补充原文链接。")
        if sitemap_error:
            return ResolvedSource(title, error="无法读取 Founderland 站点地图，请补充原文链接。")
        publication = _SOURCE_DATE.match(source[publisher.end():])
        if not publication:
            return ResolvedSource(title, error="缺少 Founderland 报道日期，请补充日期或原文链接。")
        try:
            day = date(*map(int, publication.groups())).isoformat()
        except ValueError:
            return ResolvedSource(title, error="Founderland 报道日期无效，请更正日期或补充原文链接。")
        try:
            return ResolvedSource(title, article=_founderland_article(title, day, sitemap))
        except ValueError as error:
            return ResolvedSource(title, error=str(error))

    with ThreadPoolExecutor(max_workers=8) as executor:
        return list(executor.map(resolve, entries))
