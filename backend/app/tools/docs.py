"""Technical documentation and open-web search & extraction tool.

Supports Tavily (if TAVILY_API_KEY set), SearXNG (if SEARXNG_URL set),
plus keyless DuckDuckGo (ddgs) and Wikipedia REST API so real web search works
out of the box.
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
    "Mozilla/5.0 (compatible; FieldnoteResearchAgent/2.0; +https://github.com/MahimVyas/Fieldnote)"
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
)


def _source_id(prefix: str, key: str) -> str:
    return f"{prefix}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]}"


def _is_docs_url(url: str) -> bool:
    lower = url.lower()
    return any(d in lower for d in DOCS_DOMAINS) or "/docs/" in lower or "/documentation" in lower


async def fetch_page_text(client: httpx.AsyncClient, url: str, max_chars: int = 4500) -> str | None:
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
        html = resp.text[:350_000]

        def _extract() -> str:
            soup = BeautifulSoup(html, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "svg"]):
                tag.decompose()
            container = soup.find("article") or soup.find("main") or soup.body or soup
            text = re.sub(r"\s+", " ", container.get_text(" ", strip=True)).strip()
            return text[:max_chars]

        text = await asyncio.to_thread(_extract)
        return text if len(text) >= 120 else None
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
                "search_depth": "advanced" if limit > 4 else "basic",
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
        if not url or not title:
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
        if not url or not title:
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
        if not url or not title:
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
    client: httpx.AsyncClient, query: str, limit: int = 3
) -> list[EvidenceSource]:
    try:
        resp = await client.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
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
        slug = title.replace(" ", "_")
        url = f"https://en.wikipedia.org/wiki/{slug}"
        snippet = re.sub(r"<[^>]+>", "", hit.get("snippet") or "")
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
    limit = 6 if depth == "thorough" else 3
    primary = queries[0]
    docs_query = f"{primary} documentation official guide"

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json,*/*"}
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        tasks = []
        if settings.tavily_api_key:
            if want_docs:
                tasks.append(_search_tavily(client, docs_query, limit, "docs"))
            if want_web:
                tasks.append(_search_tavily(client, primary, limit, "web"))
        elif settings.searxng_url:
            if want_docs:
                tasks.append(_search_searxng(client, docs_query, limit, "docs"))
            if want_web:
                tasks.append(_search_searxng(client, primary, limit, "web"))
        else:
            if want_docs:
                tasks.append(asyncio.to_thread(_search_ddg_sync, docs_query, limit, "docs"))
            if want_web:
                tasks.append(asyncio.to_thread(_search_ddg_sync, primary, limit, "web"))

        if want_web:
            tasks.append(_search_wikipedia(client, primary, limit=3 if depth == "thorough" else 2))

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
                seen.add(norm_url)
                if item.kind == "docs" and not want_docs and not want_web:
                    continue
                if item.kind == "web" and not want_web and want_docs:
                    if not _is_docs_url(item.url):
                        continue
                merged.append(item)

        # Fetch full clean text preview from top pages on thorough depth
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
                    if len(source.excerpt) < 220:
                        source.excerpt = preview[:900]

        return merged[: (14 if depth == "thorough" else 8)]
