"""Research paper & open-access PDF retrieval and extraction tool.

Queries arXiv, OpenAlex, Crossref, and Semantic Scholar in parallel, resolves
direct open-access PDF URLs, and extracts actual text previews from PDFs via
pypdf so the brief is grounded in real paper content.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from pypdf import PdfReader

from ..config import settings
from ..models import EvidenceSource

USER_AGENT = "FieldnoteResearchAgent/2.0 (https://github.com/MahimVyas/Fieldnote)"


def _source_id(prefix: str, key: str) -> str:
    return f"{prefix}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]}"


def _clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", value)).strip()


def _reconstruct_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not inv_index or not isinstance(inv_index, dict):
        return ""
    positions: dict[int, str] = {}
    for word, idxs in inv_index.items():
        if isinstance(idxs, list):
            for idx in idxs:
                positions[idx] = word
    if not positions:
        return ""
    return " ".join(positions[i] for i in sorted(positions))


async def extract_pdf_preview(
    client: httpx.AsyncClient,
    pdf_url: str,
    max_pages: int = 4,
) -> str | None:
    """Download an open-access PDF (size-bounded) and extract readable text."""
    try:
        async with client.stream(
            "GET",
            pdf_url,
            follow_redirects=True,
            timeout=httpx.Timeout(14.0, connect=6.0),
        ) as resp:
            if resp.status_code != 200:
                return None
            content_type = resp.headers.get("content-type", "").lower()
            chunks: list[bytes] = []
            total = 0
            async for chunk in resp.aiter_bytes(chunk_size=32_768):
                chunks.append(chunk)
                total += len(chunk)
                if total > settings.pdf_max_bytes:
                    break
            data = b"".join(chunks)

        if not data.startswith(b"%PDF") and "pdf" not in content_type:
            return None

        def _parse() -> str:
            reader = PdfReader(io.BytesIO(data))
            parts: list[str] = []
            for page in reader.pages[:max_pages]:
                txt = page.extract_text() or ""
                cleaned = re.sub(r"\s+", " ", txt).strip()
                if cleaned:
                    parts.append(cleaned)
            return "\n\n".join(parts)[:6000]

        text = await asyncio.to_thread(_parse)
        return text if len(text) >= 120 else None
    except Exception:
        return None


async def search_arxiv(
    client: httpx.AsyncClient, query: str, limit: int = 6
) -> list[EvidenceSource]:
    url = "https://export.arxiv.org/api/query"
    params = {
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": limit,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    try:
        resp = await client.get(url, params=params, timeout=settings.http_timeout_seconds)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
    except Exception:
        return []

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    results: list[EvidenceSource] = []
    for entry in root.findall("atom:entry", ns):
        raw_id = _clean_text(entry.findtext("atom:id", "", ns))
        title = _clean_text(entry.findtext("atom:title", "", ns))
        summary = _clean_text(entry.findtext("atom:summary", "", ns))
        published = _clean_text(entry.findtext("atom:published", "", ns))
        if not title or not raw_id:
            continue
        authors = [
            _clean_text(a.findtext("atom:name", "", ns))
            for a in entry.findall("atom:author", ns)
        ]
        authors = [a for a in authors if a][:6]

        pdf_url = None
        for link in entry.findall("atom:link", ns):
            if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
                pdf_url = link.attrib.get("href")
                break
        if not pdf_url and "arxiv.org/abs/" in raw_id:
            pdf_url = raw_id.replace("/abs/", "/pdf/") + ".pdf"

        year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
        results.append(
            EvidenceSource(
                id=_source_id("arxiv", raw_id),
                kind="papers",
                title=title,
                url=raw_id,
                pdf_url=pdf_url,
                authors=authors,
                year=year,
                venue="arXiv",
                provider="arXiv",
                reliability="scholarly",
                excerpt=summary[:900] if summary else title,
                agent="Paper & PDF Agent",
            )
        )
    return results


async def search_openalex(
    client: httpx.AsyncClient, query: str, limit: int = 6
) -> list[EvidenceSource]:
    url = "https://api.openalex.org/works"
    params = {"search": query, "per-page": limit}
    try:
        resp = await client.get(url, params=params, timeout=settings.http_timeout_seconds)
        resp.raise_for_status()
        payload = resp.json()
    except Exception:
        return []

    results: list[EvidenceSource] = []
    for item in payload.get("results", []):
        title = _clean_text(item.get("display_name") or item.get("title"))
        if not title:
            continue
        oa = item.get("open_access") or {}
        primary_loc = item.get("primary_location") or {}
        pdf_url = (
            (primary_loc.get("pdf_url") if isinstance(primary_loc, dict) else None)
            or (oa.get("oa_url") if isinstance(oa, dict) and str(oa.get("oa_url", "")).lower().endswith(".pdf") else None)
        )
        landing_url = (
            (primary_loc.get("landing_page_url") if isinstance(primary_loc, dict) else None)
            or item.get("doi")
            or item.get("id")
            or ""
        )
        if not landing_url:
            continue
        authors = [
            _clean_text((a.get("author") or {}).get("display_name"))
            for a in (item.get("authorships") or [])[:6]
        ]
        authors = [a for a in authors if a]
        abstract = _reconstruct_openalex_abstract(item.get("abstract_inverted_index"))
        venue = _clean_text(((primary_loc.get("source") or {}).get("display_name")) if isinstance(primary_loc, dict) else "")
        doi = item.get("doi")
        results.append(
            EvidenceSource(
                id=_source_id("openalex", landing_url),
                kind="papers",
                title=title,
                url=landing_url,
                pdf_url=pdf_url,
                authors=authors,
                year=item.get("publication_year"),
                venue=venue or "OpenAlex",
                doi=doi,
                citation_count=item.get("cited_by_count"),
                provider="OpenAlex",
                reliability="scholarly",
                excerpt=abstract[:900] if abstract else f"Scholarly work indexed in OpenAlex ({venue or 'preprint/journal'}).",
                agent="Paper & PDF Agent",
            )
        )
    return results


async def search_crossref(
    client: httpx.AsyncClient, query: str, limit: int = 5
) -> list[EvidenceSource]:
    url = "https://api.crossref.org/works"
    params = {"query": query, "rows": limit}
    try:
        resp = await client.get(url, params=params, timeout=settings.http_timeout_seconds)
        resp.raise_for_status()
        items = resp.json().get("message", {}).get("items", [])
    except Exception:
        return []

    results: list[EvidenceSource] = []
    for item in items:
        titles = item.get("title") or []
        title = _clean_text(titles[0] if titles else "")
        url_val = item.get("URL") or ""
        if not title or not url_val:
            continue
        authors = []
        for a in (item.get("author") or [])[:6]:
            full = f"{a.get('given', '')} {a.get('family', '')}".strip()
            if full:
                authors.append(full)
        issued = (item.get("issued") or {}).get("date-parts") or [[None]]
        year = issued[0][0] if issued and issued[0] else None
        containers = item.get("container-title") or []
        venue = _clean_text(containers[0] if containers else "")
        abstract = _clean_text(item.get("abstract"))
        pdf_url = None
        for link in item.get("link") or []:
            if "pdf" in str(link.get("content-type", "")).lower():
                pdf_url = link.get("URL")
                break
        results.append(
            EvidenceSource(
                id=_source_id("crossref", url_val),
                kind="papers",
                title=title,
                url=url_val,
                pdf_url=pdf_url,
                authors=authors,
                year=year if isinstance(year, int) else None,
                venue=venue or "Crossref",
                doi=item.get("DOI"),
                citation_count=item.get("is-referenced-by-count"),
                provider="Crossref",
                reliability="scholarly",
                excerpt=abstract[:900] if abstract else f"Published in {venue or 'scholarly literature'} (DOI: {item.get('DOI', 'n/a')}).",
                agent="Paper & PDF Agent",
            )
        )
    return results


async def search_semantic_scholar(
    client: httpx.AsyncClient, query: str, limit: int = 5
) -> list[EvidenceSource]:
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": query,
        "limit": limit,
        "fields": "title,url,abstract,year,authors,venue,citationCount,openAccessPdf,externalIds",
    }
    try:
        resp = await client.get(url, params=params, timeout=settings.http_timeout_seconds)
        if resp.status_code == 429:
            return []
        resp.raise_for_status()
        items = resp.json().get("data", [])
    except Exception:
        return []

    results: list[EvidenceSource] = []
    for item in items:
        title = _clean_text(item.get("title"))
        paper_url = item.get("url") or ""
        if not title or not paper_url:
            continue
        oa_pdf = (item.get("openAccessPdf") or {}).get("url")
        authors = [_clean_text(a.get("name")) for a in (item.get("authors") or [])[:6] if a.get("name")]
        doi = (item.get("externalIds") or {}).get("DOI")
        abstract = _clean_text(item.get("abstract"))
        results.append(
            EvidenceSource(
                id=_source_id("s2", paper_url),
                kind="papers",
                title=title,
                url=paper_url,
                pdf_url=oa_pdf,
                authors=authors,
                year=item.get("year"),
                venue=_clean_text(item.get("venue")) or "Semantic Scholar",
                doi=doi,
                citation_count=item.get("citationCount"),
                provider="Semantic Scholar",
                reliability="scholarly",
                excerpt=abstract[:900] if abstract else f"Indexed on Semantic Scholar ({item.get('venue') or 'paper'}).",
                agent="Paper & PDF Agent",
            )
        )
    return results


async def gather_papers(
    queries: list[str],
    depth: str = "thorough",
) -> list[EvidenceSource]:
    """Run scholarly searches across all providers and extract real PDF text."""
    per_provider = 6 if depth == "thorough" else 3
    primary_query = queries[0]
    secondary_query = queries[1] if len(queries) > 1 else primary_query

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, application/xml, */*"}
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        tasks = [
            search_arxiv(client, primary_query, limit=per_provider),
            search_openalex(client, primary_query, limit=per_provider),
            search_crossref(client, secondary_query, limit=max(2, per_provider - 1)),
            search_semantic_scholar(client, primary_query, limit=max(2, per_provider - 1)),
        ]
        if depth == "thorough" and len(queries) > 1:
            tasks.append(search_arxiv(client, secondary_query, limit=3))

        batches = await asyncio.gather(*tasks, return_exceptions=True)
        merged: list[EvidenceSource] = []
        seen: set[str] = set()
        for batch in batches:
            if isinstance(batch, Exception):
                continue
            for item in batch:
                key = re.sub(r"[^a-z0-9]", "", item.title.lower())[:80]
                if not key or key in seen:
                    continue
                seen.add(key)
                merged.append(item)

        # Extract actual text from top open-access PDFs in parallel
        pdf_candidates = [s for s in merged if s.pdf_url][: (4 if depth == "thorough" else 2)]
        if pdf_candidates:
            extracted = await asyncio.gather(
                *[
                    extract_pdf_preview(
                        client,
                        s.pdf_url,  # type: ignore[arg-type]
                        max_pages=settings.pdf_max_pages if depth == "thorough" else 2,
                    )
                    for s in pdf_candidates
                ],
                return_exceptions=True,
            )
            for source, preview in zip(pdf_candidates, extracted):
                if isinstance(preview, str) and preview:
                    source.full_text_preview = preview
                    source.pdf_extracted = True
                    if len(source.excerpt) < 200:
                        source.excerpt = preview[:900]

        return merged[: (14 if depth == "thorough" else 8)]
