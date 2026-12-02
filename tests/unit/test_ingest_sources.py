import httpx

from baseline.ingest import import_text, import_url
from baseline.store.sqlite import SQLiteRepository

SITEMAP = "https://www.founderland.ai/sitemap.xml"
LIGHT_ANCHOR = "https://www.founderland.ai/articles/light-anchor-business"
EVERY = "https://www.founderland.ai/articles/every-tool"
WRONG_EVERY = "https://www.founderland.ai/articles/every-prior-story"
EXPLICIT = "https://hao.cnyes.com/post/280467"
SUMMARY = "摘要中的说法不会成为原文证据"


def _site_map(*entries):
    urls = "".join(
        f"<url><loc>{url}</loc><lastmod>{date}</lastmod></url>" for url, date in entries
    )
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'


def _article(headline, body, head="", article_metadata=""):
    return (
        f"<html><head><title>{headline} | 新闻</title>{head}</head><body>"
        '<nav><time datetime="2026-11-28">最新动态</time></nav>'
        f"<article><h1>{headline}</h1>{article_metadata}<p>{body * 20}</p></article></body></html>"
    )


def _http(monkeypatch, pages):
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        status, html = pages[url]
        return httpx.Response(status, text=html, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    return calls


def test_daily_resolves_originals_in_order_and_reports_individual_errors(monkeypatch):
    from baseline.ingest.sources import resolve_daily_sources

    explicit_tracking = f"{EXPLICIT}?utm_source=chatgpt.com"
    calls = _http(monkeypatch, {
        SITEMAP: (200, _site_map(
            (LIGHT_ANCHOR, "2026-11-27"),
            (WRONG_EVERY, "2026-11-26"),
            (EVERY, "2026-11-28"),
        )),
        LIGHT_ANCHOR: (200, _article(
            "Light Anchor runs ten brands", "原文说小团队负责经营十个品牌。",
            '<meta property="article:published_time" content="2026-11-27T15:12:00Z">',
        )),
        WRONG_EVERY: (200, _article(
            "Every publishes a newsletter", "这篇原文刊于另一天。",
            '<meta property="article:published_time" content="2026-11-25T12:00:00Z">',
        )),
        EVERY: (200, _article(
            "Every builds a writing tool", "第二篇原文介绍团队发布写作工具。",
            '<meta property="article:published_time" content="2026-11-26T11:30:00Z">',
        )),
        explicit_tracking: (200, _article(
            "宇樹科技如何走向軟硬一體", "鉅亨號原文寫的是機器人產業。",
            f'<link rel="canonical" href="{EXPLICIT}">',
            '<time datetime="2026-11-27T08:00:00+08:00">2026-11-27</time>',
        )),
        "https://unavailable.test/article": (503, "Unavailable"),
    })
    results = resolve_daily_sources(f"""# **全球初创公司关键商业决策日报｜2026-11-28**
### **01｜Light Anchor：用两人团队经营10个消费品牌**
**决策：** {SUMMARY}
来源：Founderland，2026-11-27。
Founderland
### **02｜宇树科技：转向软硬件一体化**
来源：[北风窗商业拆解]({explicit_tracking})，2026-11-27；决策时间为2026年。
鉅亨號
### **03｜Every：推出产品**
**来源：** Founderland，2026-11-26。
### **04｜其他主体：测试提供机构名**
**来源**：其他机构，2026-11-26。
### **05｜另一主体：原文地址失败**
来源：https://unavailable.test/article，2026-11-26。
### **06｜无出处主体：缺少来源**
仅提供决策摘要。
""")

    assert results is not None
    assert [result.title for result in results] == [
        "Light Anchor：用两人团队经营10个消费品牌", "宇树科技：转向软硬件一体化",
        "Every：推出产品", "其他主体：测试提供机构名", "另一主体：原文地址失败",
        "无出处主体：缺少来源",
    ]
    first, second, third, *failed = results
    assert first.article is not None and first.error is None
    assert first.article.title == "Light Anchor runs ten brands"
    assert "原文说小团队负责经营十个品牌" in first.article.text
    assert SUMMARY not in first.article.text
    assert first.article.source_url == LIGHT_ANCHOR
    assert first.article.published_at == "2026-11-27"
    assert second.article is not None and second.error is None
    assert second.article.source_url == EXPLICIT
    assert second.article.published_at == "2026-11-27"
    assert third.article is not None and third.error is None
    assert third.article.source_url == EVERY
    assert all(result.article is None and result.error for result in failed)
    assert "其他机构" in failed[0].error
    assert "503" in failed[1].error
    assert "来源" in failed[2].error
    assert calls.count(SITEMAP) == 1


def test_founderland_requires_an_unambiguous_matching_headline_and_publication_date(monkeypatch):
    from baseline.ingest.sources import resolve_daily_sources

    another = "https://www.founderland.ai/articles/light-anchor-next"
    _http(monkeypatch, {
        SITEMAP: (200, _site_map(
            (LIGHT_ANCHOR, "2026-11-27"), (another, "2026-11-28"), (EVERY, "2026-11-27"),
        )),
        LIGHT_ANCHOR: (200, _article(
            "Light Anchor opens a store", "原文。",
            '<meta property="article:published_time" content="2026-11-27T15:12:00Z">',
        )),
        another: (200, _article(
            "Light Anchor opens another store", "原文。",
            '<meta property="article:published_time" content="2026-11-27T21:08:00Z">',
        )),
        EVERY: (200, _article(
            "Everyone opens a store", "原文。",
            '<meta property="article:published_time" content="2026-11-27T15:12:00Z">',
        )),
    })
    results = resolve_daily_sources("""01｜Light Anchor：开店
来源：Founderland，2026-11-27。
02｜Every：开店
来源：Founderland，2026-11-27。
""")

    assert results is not None
    assert all(result.article is None and result.error for result in results)
    assert "多篇" in results[0].error
    assert "未找到" in results[1].error


def test_one_malformed_source_url_does_not_stop_the_daily(monkeypatch):
    from baseline.ingest.sources import resolve_daily_sources

    def fetch(url, **kwargs):
        request = httpx.Request("GET", url)
        return httpx.Response(200, request=request, text=_article("可读原文", "公司已经推出产品。"))

    monkeypatch.setattr(httpx, "get", fetch)
    results = resolve_daily_sources("""01｜甲公司：坏链接
来源：https://example.test:wrong/news
02｜乙公司：可读链接
来源：https://example.test/news
""")
    assert results is not None
    assert results[0].error
    assert results[1].article is not None


def test_ordinary_text_is_not_a_daily(monkeypatch):
    from baseline.ingest.sources import resolve_daily_sources

    calls = _http(monkeypatch, {})
    assert resolve_daily_sources("# 研究文章\n1. 起因\n2. 结果\n来源：公开资料") is None
    assert resolve_daily_sources("01｜上篇\n02｜下篇") is None
    assert calls == []


def test_import_url_preserves_original_publication_metadata_and_normalizes_tracking(tmp_path, monkeypatch):
    repo = SQLiteRepository(tmp_path / "documents.sqlite")
    url = "https://example.test/post?id=7&signature=abc%20def&utm_source=feed#origin"
    _http(monkeypatch, {url: (200, _article(
        "报道标题", "这是一段真实报道，将用于后续证据抽取。",
        '<link rel="canonical" href="https://example.test/">',
        '<time itemprop="dateModified" datetime="2026-11-28T03:00:00Z"></time>'
        '<time itemprop="datePublished" datetime="2026-11-27T04:00:00Z"></time>',
    ))})

    doc = import_url(repo, url)

    assert doc.title == "报道标题"
    assert doc.source_url == "https://example.test/post?id=7&signature=abc%20def"
    assert repo.get_document(doc.id).published_at == "2026-11-27"


def test_source_url_key_identifies_legacy_tracking_variants():
    from baseline.ingest.sources import source_url_key

    assert source_url_key("https://www.Example.test/post?p=2&id=7&utm_medium=feed#origin") == (
        source_url_key("https://example.test/post?id=7&p=2")
    )
    assert source_url_key("https://example.test/post?id=7") != (
        source_url_key("https://example.test/post?id=8")
    )


def test_fetching_already_saved_full_text_adds_its_source(tmp_path, monkeypatch):
    from baseline.ingest.sources import fetch_article

    repo = SQLiteRepository(tmp_path / "documents.sqlite")
    url = "https://example.test/report"
    _http(monkeypatch, {url: (200, _article(
        "报道标题", "之前已经保存了完整的报道正文。",
        '<meta property="article:published_time" content="2026-11-27">',
    ))})
    article = fetch_article(url)
    previous = import_text(repo, "旧标题", article.text)

    added = import_url(repo, url)

    assert added.id == previous.id and added.raw_text == previous.raw_text
    assert added.source_url == url and added.published_at == "2026-11-27"
    assert repo.get_document(added.id) == added

    repo.update_document(previous.model_copy(update={"status": "processed"}))
    saved = repo.get_document(added.id)
    assert saved.status == "processed"
    assert saved.source_url == url and saved.published_at == "2026-11-27"
