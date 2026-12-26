"""Technical documentation and open-web search & extraction tool.

Supports Tavily (if TAVILY_API_KEY set), SearXNG (if SEARXNG_URL set),
plus keyless DuckDuckGo (ddgs) and Wikipedia REST API with strict topical
relevance filtering and query-focused article extraction.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from ..config import settings
from ..models import EvidenceSource

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)

DOCS_DOMAINS = (
    "docs.",
    "developer.",
    "readthedocs.io",
    "mdn",
    "mozilla.org",
    "python.org",
    "langchain.com",
    "langchain-ai.github.io",
    "fastapi.tiangolo.com",
    "react.dev",
    "vite.dev",
    "render.com/docs",
    "huggingface.co/docs",
    "pytorch.org/docs",
    "tensorflow.org",
    "github.com",
    "arxiv.org",
    "kubernetes.io/docs",
    "postgresql.org/docs",
    "redis.io/docs",
    "openai.com/api",
    "docs.anthropic.com",
)

LOW_VALUE_DOMAINS = (
    "pinterest.",
    "quora.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "reddit.com/r/all",
)

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "what", "how", "why",
    "are", "was", "were", "have", "has", "had", "into", "about", "does", "can",
    "will", "would", "could", "should", "best", "explain", "give", "find", "need",
    "want", "please", "help", "over", "between", "using", "use", "used",
    "documentation", "official", "guide", "docs",
}


def _source_id(prefix: str, key: str) -> str:
    return f"{prefix}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]}"


def _is_docs_url(url: str) -> bool:
    lower = url.lower()
    return any(d in lower for d in DOCS_DOMAINS) or "/docs/" in lower or "/documentation" in lower


def _is_low_value(url: str) -> bool:
    lower = url.lower()
    return any(d in lower for d in LOW_VALUE_DOMAINS)


def _core_terms(query: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-\+]{1,}", query):
        low = tok.lower()
        if low in STOPWORDS or len(low) < 2 or low in seen:
            continue
        if len(low) == 2 and not tok.isupper() and low not in {"ai", "ml", "rl", "os", "db", "js", "ts", "py"}:
            continue
        seen.add(low)
        out.append(low)
    return out[:6]


def _term_ratio(text: str, terms: list[str]) -> float:
    if not terms:
        return 1.0
    low = text.lower()
    hits = sum(1 for t in terms if t in low)
    return hits / len(terms)


def _relevant_excerpt(text: str, terms: list[str], max_chars: int = 900) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not terms or len(cleaned) <= max_chars:
        return cleaned[:max_chars]
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    scored: list[tuple[int, int, str]] = []
    for i, s in enumerate(sentences):
        if len(s) < 40:
            continue
        low = s.lower()
        hits = sum(1 for t in terms if t in low)
        if hits > 0:
            scored.append((hits, i, s))
    if not scored:
        return cleaned[:max_chars]
    scored.sort(key=lambda item: (-item[0], item[1]))
    chosen = sorted(item[1] for item in scored[:5])
    return " ".join(sentences[i] for i in chosen)[:max_chars]


async def fetch_page_text(client: httpx.AsyncClient, url: str, max_chars: int = 5500) -> str | None:
    try:
        resp = await client.get(
            url,
            follow_redirects=True,
            timeout=httpx.Timeout(10.0, connect=5.0),
        )
        if resp.status_code != 200:
            return None
        ctype = resp.headers.get("content-type", "").lower()
        if "text/html" not in ctype and "text/plain" not in ctype:
            return None
        html = resp.text[:400_000]

        def _extract() -> str:
            soup = BeautifulSoup(html, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "svg", "form", "button"]):
                tag.decompose()
            container = soup.find("article") or soup.find("main") or soup.find(role="main") or soup.body or soup
            text = re.sub(r"\s+", " ", container.get_text(" ", strip=True)).strip()
            return text[:max_chars]

        text = await asyncio.to_thread(_extract)
        return text if len(text) >= 150 else None
    except Exception:
        return None


async def _search_tavily(
    client: httpx.AsyncClient, query: str, limit: int, kind: str
) -> list[EvidenceSource]:
    if not settings.tavily_api_key:
        return []
    try:
        resp = await client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": settings.tavily_api_key,
                "query": query,
                "max_results": limit,
                "search_depth": "advanced",
                "include_raw_content": False,
            },
            timeout=15.0,
        )
        resp.raise_for_status()
        items = resp.json().get("results", [])
    except Exception:
        return []

    results: list[EvidenceSource] = []
    for item in items:
        url = item.get("url") or ""
        title = (item.get("title") or "").strip()
        if not url or not title or _is_low_value(url):
            continue
        is_docs = kind == "docs" or _is_docs_url(url)
        results.append(
            EvidenceSource(
                id=_source_id("tavily", url),
                kind="docs" if is_docs else "web",
                title=title,
                url=url,
                provider="Tavily",
                reliability="official_docs" if is_docs else "web_context",
                excerpt=(item.get("content") or title)[:900],
                agent="Docs & Web Agent",
            )
        )
    return results


async def _search_searxng(
    client: httpx.AsyncClient, query: str, limit: int, kind: str
) -> list[EvidenceSource]:
    if not settings.searxng_url:
        return []
    try:
        resp = await client.get(
            f"{settings.searxng_url.rstrip('/')}/search",
            params={"q": query, "format": "json"},
            timeout=settings.http_timeout_seconds,
        )
        resp.raise_for_status()
        items = resp.json().get("results", [])[:limit]
    except Exception:
        return []

    results: list[EvidenceSource] = []
    for item in items:
        url = item.get("url") or ""
        title = (item.get("title") or "").strip()
        if not url or not title or _is_low_value(url):
            continue
        is_docs = kind == "docs" or _is_docs_url(url)
        results.append(
            EvidenceSource(
                id=_source_id("searx", url),
                kind="docs" if is_docs else "web",
                title=title,
                url=url,
                provider="SearXNG",
                reliability="official_docs" if is_docs else "web_context",
                excerpt=(item.get("content") or title)[:900],
                agent="Docs & Web Agent",
            )
        )
    return results


def _search_ddg_sync(query: str, limit: int, kind: str) -> list[EvidenceSource]:
    try:
        from ddgs import DDGS
    except ImportError:
        return []

    try:
        with DDGS() as ddgs:
            items = list(ddgs.text(query, max_results=limit))
    except Exception:
        return []

    results: list[EvidenceSource] = []
    for item in items:
        url = item.get("href") or item.get("url") or ""
        title = (item.get("title") or "").strip()
        if not url or not title or _is_low_value(url):
            continue
        is_docs = kind == "docs" or _is_docs_url(url)
        results.append(
            EvidenceSource(
                id=_source_id("ddg", url),
                kind="docs" if is_docs else "web",
                title=title,
                url=url,
                provider="DuckDuckGo",
                reliability="official_docs" if is_docs else "web_context",
                excerpt=(item.get("body") or title)[:900],
                agent="Docs & Web Agent",
            )
        )
    return results


async def _search_wikipedia(
    client: httpx.AsyncClient, query: str, terms: list[str], limit: int = 3
) -> list[EvidenceSource]:
    wiki_q = " ".join(terms[:4]) or query
    try:
        resp = await client.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": wiki_q,
                "srlimit": limit,
                "format": "json",
                "utf8": 1,
            },
            timeout=settings.http_timeout_seconds,
        )
        resp.raise_for_status()
        hits = resp.json().get("query", {}).get("search", [])
    except Exception:
        return []

    results: list[EvidenceSource] = []
    for hit in hits:
        title = hit.get("title") or ""
        if not title:
            continue
        snippet = re.sub(r"<[^>]+>", "", hit.get("snippet") or "")
        if _term_ratio(f"{title} {snippet}", terms) < 0.34:
            continue
        slug = title.replace(" ", "_")
        url = f"https://en.wikipedia.org/wiki/{slug}"
        results.append(
            EvidenceSource(
                id=_source_id("wiki", url),
                kind="web",
                title=title,
                url=url,
                provider="Wikipedia",
                reliability="web_context",
                excerpt=snippet[:900] or title,
                agent="Docs & Web Agent",
            )
        )
    return results


async def gather_docs_and_web(
    queries: list[str],
    want_docs: bool = True,
    want_web: bool = True,
    depth: str = "thorough",
) -> list[EvidenceSource]:
    limit = 8 if depth == "thorough" else 4
    primary = queries[0]
    terms = _core_terms(primary)
    core_phrase = " ".join(terms[:5]) or primary
    docs_query = f"{core_phrase} documentation"

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json,*/*"}
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        tasks = []
        if settings.tavily_api_key:
            if want_docs:
                tasks.append(_search_tavily(client, docs_query, limit, "docs"))
            if want_web:
                tasks.append(_search_tavily(client, core_phrase, limit, "web"))
        elif settings.searxng_url:
            if want_docs:
                tasks.append(_search_searxng(client, docs_query, limit, "docs"))
            if want_web:
                tasks.append(_search_searxng(client, core_phrase, limit, "web"))
        else:
            if want_docs:
                tasks.append(asyncio.to_thread(_search_ddg_sync, docs_query, limit, "docs"))
            if want_web:
                tasks.append(asyncio.to_thread(_search_ddg_sync, core_phrase, limit, "web"))

        if want_web:
            tasks.append(_search_wikipedia(client, core_phrase, terms=terms, limit=3 if depth == "thorough" else 2))

        batches = await asyncio.gather(*tasks, return_exceptions=True)
        merged: list[EvidenceSource] = []
        seen: set[str] = set()
        for batch in batches:
            if isinstance(batch, Exception):
                continue
            for item in batch:
                norm_url = item.url.split("#")[0].rstrip("/").lower()
                if norm_url in seen:
                    continue
                if _term_ratio(f"{item.title} {item.excerpt}", terms) < 0.3:
                    continue
                seen.add(norm_url)
                if item.kind == "web" and not want_web and want_docs and not _is_docs_url(item.url):
                    continue
                merged.append(item)

        merged.sort(
            key=lambda s: (
                1 if s.kind == "docs" else 0,
                _term_ratio(f"{s.title} {s.excerpt}", terms),
            ),
            reverse=True,
        )

        # Fetch full clean text preview from top relevant pages
        enrich_targets = [
            s for s in merged if urlparse(s.url).scheme in ("http", "https") and "youtube.com" not in s.url
        ][: (4 if depth == "thorough" else 2)]
        if enrich_targets:
            previews = await asyncio.gather(
                *[fetch_page_text(client, s.url) for s in enrich_targets],
                return_exceptions=True,
            )
            for source, preview in zip(enrich_targets, previews):
                if isinstance(preview, str) and preview:
                    source.full_text_preview = preview
                    focused = _relevant_excerpt(preview, terms, max_chars=900)
                    if len(focused) >= 120:
                        source.excerpt = focused

        return merged[: (14 if depth == "thorough" else 8)]
