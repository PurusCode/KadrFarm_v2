from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Optional

log = logging.getLogger(__name__)

# Official domains whitelist — по брендам.
# Если в теме/транскрипте найден бренд → ищем на его официальных доменах.
OFFICIAL_DOMAINS = {
    "apple":    ["apple.com", "support.apple.com", "developer.apple.com"],
    "openai":   ["openai.com", "platform.openai.com", "help.openai.com"],
    "google":   ["blog.google", "support.google.com", "developers.google.com", "ai.google", "deepmind.google"],
    "microsoft": ["microsoft.com", "learn.microsoft.com", "blogs.microsoft.com"],
    "nvidia":   ["nvidia.com", "blogs.nvidia.com"],
    "meta":     ["about.meta.com", "ai.meta.com"],
    "anthropic": ["anthropic.com", "docs.anthropic.com"],
    "samsung":  ["samsung.com", "news.samsung.com"],
    "huawei":   ["huawei.com", "consumer.huawei.com"],
    "amd":      ["amd.com", "community.amd.com"],
}

# Известные продукты — для извлечения терминов из текста
KNOWN_PRODUCTS = [
    "iPhone", "iPad", "Apple Watch", "AirPods", "Mac", "macOS",
    "iOS", "Siri", "Siri AI", "Apple Intelligence", "Face ID", "Health Age",
    "ChatGPT", "GPT-4", "GPT-5", "OpenAI", "SkyDive", "Skydive", "Muse",
    "WhatsApp", "Google Gemini", "Gemini", "Android", "Pixel",
    "NVIDIA", "CUDA", "DeepSeek", "Huawei", "Ascend", "AMD",
    "Microsoft", "Copilot", "Windows", "Claude", "Anthropic",
    "Duo", "Vision Pro", "Galaxy",
]

# Brand → domain mapping (для автоопределения)
_BRAND_TO_DOMAIN_KEY = {
    "apple": "apple", "iphone": "apple", "ipad": "apple", "ios": "apple",
    "macos": "apple", "siri": "apple", "apple intelligence": "apple",
    "health age": "apple", "face id": "apple", "airpods": "apple",
    "apple watch": "apple", "vision pro": "apple",
    "openai": "openai", "chatgpt": "openai", "gpt-4": "openai", "gpt-5": "openai",
    "skydive": "openai", "muse": "openai",
    "google": "google", "gemini": "google", "android": "google", "pixel": "google",
    "deepmind": "google",
    "microsoft": "microsoft", "copilot": "microsoft", "windows": "microsoft",
    "nvidia": "nvidia", "cuda": "nvidia",
    "meta": "meta", "llama": "meta",
    "anthropic": "anthropic", "claude": "anthropic",
    "samsung": "samsung", "galaxy": "samsung",
    "huawei": "huawei", "ascend": "huawei",
    "amd": "amd", "radeon": "amd",
}


@dataclass
class ExternalFact:
    """Один официальный источник: URL + заголовок + snippet + извлечённый текст."""
    url: str
    title: str = ""
    snippet: str = ""
    content: str = ""


@dataclass
class EnrichResult:
    """Результат enrich: список фактов + метаинформация."""
    facts: list[ExternalFact] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    products: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.facts


def _detect_products(text: str) -> list[str]:
    """Извлечь известные продукты/бренды из текста (case-insensitive)."""
    if not text:
        return []
    lower = text.lower()
    found = []
    for prod in KNOWN_PRODUCTS:
        if prod.lower() in lower:
            found.append(prod)
    # убрать дубли по lower (iPhone и iphone)
    seen = set()
    result = []
    for p in found:
        k = p.lower()
        if k in seen:
            continue
        seen.add(k)
        result.append(p)
    return result


def _detect_domains(products: list[str], text: str) -> list[str]:
    """Определить official domains по products и тексту."""
    lower = (text or "").lower()
    brand_keys = set()
    for p in products:
        k = p.lower()
        if k in _BRAND_TO_DOMAIN_KEY:
            brand_keys.add(_BRAND_TO_DOMAIN_KEY[k])
    # fallback — если products не дали, ищем бренды в тексте
    if not brand_keys:
        for term, bkey in _BRAND_TO_DOMAIN_KEY.items():
            if term in lower:
                brand_keys.add(bkey)
    domains = []
    for bkey in brand_keys:
        domains.extend(OFFICIAL_DOMAINS.get(bkey, []))
    # уникальные, порядок сохраняем
    seen = set()
    result = []
    for d in domains:
        if d not in seen:
            seen.add(d)
            result.append(d)
    return result


def _build_queries(products: list[str], domains: list[str], topic_ru: str) -> list[str]:
    """Построить поисковые запросы (max 3)."""
    queries: list[str] = []
    # 1. Site-restricted на официальный домен с продуктами
    if domains and products:
        queries.append(f"site:{domains[0]} {' '.join(products[:2])}")
    # 2. Общий запрос про продукт + "announcement" / "release"
    if products:
        queries.append(f"{products[0]} announcement release 2026")
    # 3. Простой topic (может работать на русском)
    if topic_ru:
        queries.append(topic_ru)
    return queries[:3]


def _ddg_search(query: str, max_results: int = 5) -> list[dict]:
    """DuckDuckGo search. Returns [{title, url, snippet}] or [] on error."""
    try:
        from ddgs import DDGS
    except ImportError:
        log.warning("enrich: ddgs not installed (pip install ddgs). Search disabled.")
        return []
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        out = []
        for r in results:
            url = r.get("href") or r.get("url") or r.get("link") or ""
            if not url:
                continue
            out.append({
                "title": r.get("title", "") or "",
                "url": url,
                "snippet": r.get("body") or r.get("snippet") or r.get("description") or "",
            })
        return out
    except Exception as exc:
        log.warning("enrich: ddg search failed for %r: %s", query, exc)
        return []


def _fetch_page(url: str, timeout: int = 12) -> Optional[str]:
    """Извлечь текст из HTML (trafilatura). None on error."""
    try:
        import trafilatura
    except ImportError:
        log.warning("enrich: trafilatura not installed (pip install trafilatura). Fetch disabled.")
        return None
    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return None
        text = trafilatura.extract(
            downloaded,
            include_comments=False,
            include_tables=False,
            favor_recall=True,
        )
        return text or None
    except Exception as exc:
        log.warning("enrich: fetch failed for %s: %s", url, exc)
        return None


def _is_official(url: str, domains: list[str]) -> bool:
    """URL принадлежит официальному домену?"""
    if not domains:
        return False  # без whitelist нельзя объявлять найденный сайт официальным
    try:
        from urllib.parse import urlparse
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    for d in domains:
        d = d.lower()
        if host == d or host.endswith("." + d):
            return True
    return False


def enrich(
    topic_ru: str,
    transcript_text: str = "",
    *,
    max_queries: int = 3,
    max_results_per_query: int = 3,
    max_facts: int = 5,
    max_content_chars: int = 1800,
    fetch_content: bool = True,
) -> EnrichResult:
    """
    Найти официальные источники по теме.

    Алгоритм:
    1. Detect products (из topic + transcript) → domains
    2. Build queries (site-restricted + general + topic)
    3. DDG search → filter по official domains
    4. Fetch page content (trafilatura) → extract text
    5. Return EnrichResult

    Никогда не падает (все ошибки → warning + пустой результат).
    Стоимость: 0 MWS (только web requests).
    """
    result = EnrichResult()

    # 1. Products + domains
    combined_text = f"{topic_ru}\n{transcript_text[:4000]}" if transcript_text else topic_ru
    result.products = _detect_products(combined_text)
    result.domains = _detect_domains(result.products, combined_text)

    log.info(
        "enrich: products=%s, domains=%s",
        result.products[:5], result.domains[:5],
    )

    # 2. Queries
    result.queries = _build_queries(result.products, result.domains, topic_ru)[:max_queries]
    if not result.queries:
        log.warning("enrich: no queries built (empty topic/products)")
        return result

    # 3. Search → filter → fetch
    seen_urls: set[str] = set()
    for q in result.queries:
        hits = _ddg_search(q, max_results=max_results_per_query)
        for hit in hits:
            if len(result.facts) >= max_facts:
                break
            url = hit["url"]
            if url in seen_urls:
                continue
            if not _is_official(url, result.domains):
                log.debug("enrich: skip non-official %s", url)
                continue
            seen_urls.add(url)

            content = ""
            if fetch_content:
                content = _fetch_page(url) or ""
                content = content[:max_content_chars]

            result.facts.append(ExternalFact(
                url=url,
                title=hit.get("title", ""),
                snippet=hit.get("snippet", ""),
                content=content,
            ))
        if len(result.facts) >= max_facts:
            break

    log.info(
        "enrich: %d facts found (queries=%d, fetched=%d)",
        len(result.facts), len(result.queries),
        sum(1 for f in result.facts if f.content),
    )
    return result


def format_enrich_context(result: EnrichResult, max_content_chars: int = 800) -> str:
    """
    Форматировать результат в строку для prompt Script Writer.

    Возвращает пустую строку, если facts пусто.
    """
    if not result.facts:
        return ""

    lines = [
        "ОФИЦИАЛЬНЫЕ ИСТОЧНИКИ (проверенные факты + URL):",
        "",
        "Используй эти источники как ГЛАВНЫЙ источник фактов. Транскрипт — "
        "только подсказка для угла/структуры. Если противоречие → бери official.",
        "",
    ]
    for i, f in enumerate(result.facts, 1):
        lines.append(f"[{i}] {f.title or '(no title)'}")
        lines.append(f"URL: {f.url}")
        if f.snippet:
            lines.append(f"Кратко: {f.snippet[:300]}")
        if f.content:
            lines.append(f"Текст: {f.content[:max_content_chars]}")
        lines.append("")
    lines.append("КОНЕЦ ОФИЦИАЛЬНЫХ ИСТОЧНИКОВ.")
    return "\n".join(lines)