import pytest

from kadrfarm.topics.enrich import (
    enrich, format_enrich_context,
    _detect_products, _detect_domains, _build_queries,
    _is_official, EnrichResult, ExternalFact,
)


def test_detect_products_apple():
    text = "В обновлении iOS 27.3 Siri AI получил новые функции Apple Intelligence"
    products = _detect_products(text)
    assert "iOS" in products
    assert "Siri AI" in products
    assert "Apple Intelligence" in products


def test_detect_products_openai():
    text = "ChatGPT SkyDive — новый агент от OpenAI"
    products = _detect_products(text)
    assert "ChatGPT" in products
    assert "OpenAI" in products


def test_detect_products_empty():
    assert _detect_products("") == []
    assert _detect_products("просто текст без брендов") == []


def test_detect_domains_apple():
    products = ["iOS", "Siri AI", "Apple Intelligence"]
    domains = _detect_domains(products, "iOS 27.3")
    assert "apple.com" in domains
    assert "support.apple.com" in domains


def test_detect_domains_fallback_text():
    # products пуст, но бренд в тексте
    domains = _detect_domains([], "В iOS 27.3 новая функция Health Age")
    assert "apple.com" in domains


def test_detect_domains_unknown():
    domains = _detect_domains(["UnknownBrand"], "some text")
    assert domains == []


def test_build_queries_with_domains():
    products = ["iOS", "Siri AI"]
    domains = ["apple.com", "support.apple.com"]
    queries = _build_queries(products, domains, "iOS 27.3: новые функции")
    assert len(queries) == 3
    assert "site:apple.com" in queries[0]
    assert "iOS" in queries[0]
    assert any("announcement" in q for q in queries)


def test_build_queries_no_domains():
    queries = _build_queries(["ChatGPT"], [], "Что нового в ChatGPT")
    # site-restricted не добавляется
    assert not any("site:" in q for q in queries)
    assert len(queries) >= 1


def test_is_official_true():
    assert _is_official("https://apple.com/newsroom/2026/ios-27", ["apple.com", "support.apple.com"])
    assert _is_official("https://support.apple.com/guide/health", ["apple.com"])
    assert _is_official("https://www.apple.com/ios", ["apple.com"])


def test_is_official_false():
    assert not _is_official("https://randomblog.com/ios-27", ["apple.com"])
    assert not _is_official("https://apple.com.evil.io/fake", ["apple.com"])


def test_is_official_no_whitelist():
    # Без доверенного домена нельзя объявлять источник официальным.
    assert not _is_official("https://anything.com/x", [])


def test_enrich_no_ddg_returns_empty():
    """Если ddgs не установлен — пустой результат, не падает."""
    # monkeypatch DDGS import — или просто вызвать с патчем _ddg_search
    import kadrfarm.topics.enrich as enrich_mod
    original = enrich_mod._ddg_search
    enrich_mod._ddg_search = lambda q, max_results=5: []
    try:
        er = enrich("iOS 27.3: новые функции", "Транскрипт про iOS 27.3", fetch_content=False)
        assert er.is_empty()
        assert er.products  # products всё равно определены
    finally:
        enrich_mod._ddg_search = original


def test_enrich_filters_non_official(monkeypatch):
    """Non-official URLs отфильтровываются."""
    import kadrfarm.topics.enrich as enrich_mod
    fake_hits = [
        {"title": "Random blog", "url": "https://randomblog.com/ios", "snippet": "x"},
        {"title": "Apple Newsroom", "url": "https://apple.com/newsroom/2026/ios", "snippet": "official"},
        {"title": "Another random", "url": "https://forum.example.com/thread", "snippet": "y"},
    ]
    monkeypatch.setattr(enrich_mod, "_ddg_search", lambda q, max_results=5: fake_hits)
    monkeypatch.setattr(enrich_mod, "_fetch_page", lambda url, timeout=12: None)
    er = enrich("iOS 27.3: новые функции", "про iOS", fetch_content=False)
    assert len(er.facts) == 1
    assert "apple.com" in er.facts[0].url


def test_enrich_dedupe_urls(monkeypatch):
    """Один URL не дублируется между запросами."""
    import kadrfarm.topics.enrich as enrich_mod
    fake_hits = [
        {"title": "Apple Newsroom", "url": "https://apple.com/newsroom/ios-27", "snippet": "x"},
    ]
    monkeypatch.setattr(enrich_mod, "_ddg_search", lambda q, max_results=5: fake_hits)
    monkeypatch.setattr(enrich_mod, "_fetch_page", lambda url, timeout=12: None)
    er = enrich("iOS 27.3: новые функции", "про iOS", fetch_content=False)
    # 3 queries × 1 hit = но URL один → только 1 fact
    assert len(er.facts) == 1


def test_enrich_fetches_content(monkeypatch):
    """fetch_content=True → content подтягивается."""
    import kadrfarm.topics.enrich as enrich_mod
    fake_hits = [
        {"title": "Apple Newsroom", "url": "https://apple.com/newsroom/ios-27", "snippet": "x"},
    ]
    monkeypatch.setattr(enrich_mod, "_ddg_search", lambda q, max_results=5: fake_hits)
    monkeypatch.setattr(enrich_mod, "_fetch_page", lambda url, timeout=12: "Full article text about Siri AI and Health Age.")
    er = enrich("iOS 27.3: новые функции", "про iOS", fetch_content=True)
    assert len(er.facts) == 1
    assert "Health Age" in er.facts[0].content


def test_enrich_max_facts_cap(monkeypatch):
    """Количество facts ограничено max_facts."""
    import kadrfarm.topics.enrich as enrich_mod
    fake_hits = [
        {"title": f"Page {i}", "url": f"https://apple.com/newsroom/page-{i}", "snippet": f"s{i}"}
        for i in range(10)
    ]
    monkeypatch.setattr(enrich_mod, "_ddg_search", lambda q, max_results=5: fake_hits)
    monkeypatch.setattr(enrich_mod, "_fetch_page", lambda url, timeout=12: None)
    er = enrich("iOS 27.3", "pro iOS", max_facts=3, fetch_content=False)
    assert len(er.facts) <= 3


def test_format_enrich_context_empty():
    assert format_enrich_context(EnrichResult()) == ""


def test_format_enrich_context_with_facts():
    er = EnrichResult(
        facts=[
            ExternalFact(
                url="https://apple.com/newsroom/ios-27",
                title="Apple Newsroom: iOS 27.3",
                snippet="Новые возможности Siri AI",
                content="Siri AI теперь работает с Health Age и Apple Intelligence.",
            ),
        ],
        queries=["site:apple.com iOS Siri AI"],
        products=["iOS", "Siri AI"],
        domains=["apple.com"],
    )
    ctx = format_enrich_context(er)
    assert "ОФИЦИАЛЬНЫЕ ИСТОЧНИКИ" in ctx
    assert "URL: https://apple.com/newsroom/ios-27" in ctx
    assert "Siri AI" in ctx
    assert "Health Age" in ctx
    assert "КОНЕЦ ОФИЦИАЛЬНЫХ" in ctx


def test_format_enrich_context_multiple_facts():
    er = EnrichResult(facts=[
        ExternalFact(url="https://apple.com/a", title="A", snippet="x"),
        ExternalFact(url="https://apple.com/b", title="B", snippet="y"),
    ])
    ctx = format_enrich_context(er)
    assert "[1]" in ctx
    assert "[2]" in ctx
    assert "https://apple.com/a" in ctx
    assert "https://apple.com/b" in ctx