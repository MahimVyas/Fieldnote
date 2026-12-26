"""Research paper & open-access PDF retrieval and extraction tool.

Uses precision queries across arXiv (explicit AND/phrase matching), OpenAlex
(title_and_abstract.search), Crossref (query.bibliographic), and Semantic
Scholar, then extracts query-relevant passages from open-access PDFs via pypdf.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import re
import xml.etree.ElementTree as ET

import httpx
from pypdf import PdfReader

from ..config import settings
from ..models import EvidenceSource

USER_AGENT = "FieldnoteResearchAgent/2.1 (https://github.com/MahimVyas/Fieldnote)"

QUERY_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "what", "how", "why",
    "who", "when", "where", "are", "was", "were", "have", "has", "had", "into",
    "about", "does", "can", "will", "would", "could", "should", "best", "explain",
    "give", "find", "need", "want", "please", "help", "over", "between", "using",
    "use", "used", "papers", "paper", "research", "pdf", "pdfs", "article",
    "articles", "survey", "study", "studies", "tell", "show", "make", "work",
    "works", "working", "compare", "comparison", "difference", "differences",
    "vs", "versus", "latest", "recent", "good", "top", "most", "more", "some",
}


def _source_id(prefix: str, key: str) -> str:
    return f"{prefix}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]}"


def _clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", value)).strip()


def _extract_core_terms(query: str, max_terms: int = 6) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-\+\.]{1,}", query)
    seen: set[str] = set()
    terms: list[str] = []
    for tok in tokens:
        low = tok.lower().strip(".-")
        if len(low) < 2 or low in QUERY_STOPWORDS or low in seen:
            continue
        # Keep short acronyms (AI, ML, RL, LLM, RAG, GPU, NLP, etc.)
        if len(low) == 2 and not tok.isupper() and low not in {"ai", "ml", "rl", "os", "db", "io", "ui", "ux"}:
            continue
        seen.add(low)
        terms.append(tok.strip(".-"))
    return terms[:max_terms]


def _term_match_ratio(text: str, terms: list[str]) -> float:
    if not terms:
        return 1.0
    low = text.lower()
    hits = sum(1 for t in terms if t.lower() in low)
    return hits / len(terms)


def _select_relevant_passage(text: str, terms: list[str], max_chars: int = 900) -> str:
    """Pick the most query-relevant contiguous sentences instead of headers."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return ""
    if not terms or len(cleaned) <= max_chars:
        return cleaned[:max_chars]

    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    if len(sentences) <= 3:
        return cleaned[:max_chars]

    lower_terms = [t.lower() for t in terms]
    scored: list[tuple[float, int, str]] = []
    for idx, sent in enumerate(sentences):
        if len(sent) < 35:
            continue
        low = sent.lower()
        hits = sum(1 for t in lower_terms if t in low)
        if hits == 0:
            continue
        # Slight bonus for informative length and early abstract/intro position
        pos_bonus = 0.25 if idx < 15 else 0.0
        scored.append((hits + pos_bonus, idx, sent))

    if not scored:
        return cleaned[:max_chars]

    scored.sort(key=lambda item: (-item[0], item[1]))
    chosen_indices = sorted(item[1] for item in scored[:5])
    joined = " ".join(sentences[i] for i in chosen_indices)
    return joined[:max_chars]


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
    terms: list[str],
    max_pages: int = 5,
) -> tuple[str | None, str | None]:
    """Download an open-access PDF and return (full_preview, relevant_excerpt)."""
    try:
        async with client.stream(
            "GET",
            pdf_url,
            follow_redirects=True,
            timeout=httpx.Timeout(14.0, connect=6.0),
        ) as resp:
            if resp.status_code != 200:
                return None, None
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
            return None, None

        def _parse() -> str:
            reader = PdfReader(io.BytesIO(data))
            parts: list[str] = []
            for page in reader.pages[:max_pages]:
                txt = page.extract_text() or ""
                cleaned = re.sub(r"\s+", " ", txt).strip()
                if cleaned:
                    parts.append(cleaned)
            return "\n\n".join(parts)[:8000]

        text = await asyncio.to_thread(_parse)
        if len(text) < 120:
            return None, None
        excerpt = _select_relevant_passage(text, terms, max_chars=900)
        return text[:6000], excerpt
    except Exception:
        return None, None


async def search_arxiv(
    client: httpx.AsyncClient, query: str, limit: int = 6
) -> list[EvidenceSource]:
    """Search arXiv using explicit AND clauses across core terms.

    Note: arXiv treats spaces inside `all:...` as OR, which previously flooded
    results with unrelated papers matching a single common word.
    """
    terms = _extract_core_terms(query, max_terms=5)
    if not terms:
        return []
    # Require top terms with AND for high precision; fall back to first 2 terms if strict returns 0
    queries_to_try = [" AND ".join(f'all:"{t}"' if "-" in t else f"all:{t}" for t in terms[:4])]
    if len(terms) > 2:
        queries_to_try.append(" AND ".join(f"all:{t}" for t in terms[:2]))

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    results: list[EvidenceSource] = []
    for search_expr in queries_to_try:
        try:
            resp = await client.get(
                "https://export.arxiv.org/api/query",
                params={
                    "search_query": search_expr,
                    "start": 0,
                    "max_results": limit,
                    "sortBy": "relevance",
                    "sortOrder": "descending",
                },
                timeout=settings.http_timeout_seconds,
            )
            resp.raise_for_status()
            root = ET.fromstring(resp.text)
        except Exception:
            continue

        entries = root.findall("atom:entry", ns)
        if not entries:
            continue

        for entry in entries:
            raw_id = _clean_text(entry.findtext("atom:id", "", ns))
            title = _clean_text(entry.findtext("atom:title", "", ns))
            summary = _clean_text(entry.findtext("atom:summary", "", ns))
            published = _clean_text(entry.findtext("atom:published", "", ns))
            if not title or not raw_id:
                continue
            if _term_match_ratio(f"{title} {summary}", terms) < 0.34:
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
                    excerpt=_select_relevant_passage(summary, terms, max_chars=900) if summary else title,
                    agent="Paper & PDF Agent",
                )
            )
        if results:
            break
    return results


async def search_openalex(
    client: httpx.AsyncClient, query: str, limit: int = 8
) -> list[EvidenceSource]:
    terms = _extract_core_terms(query, max_terms=6)
    clean_query = " ".join(terms) or query
    url = "https://api.openalex.org/works"
    params = {
        "filter": f"title_and_abstract.search:{clean_query}",
        "sort": "relevance_score:desc",
        "per-page": limit,
    }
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
        abstract = _reconstruct_openalex_abstract(item.get("abstract_inverted_index"))
        if _term_match_ratio(f"{title} {abstract}", terms) < 0.34:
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
                excerpt=_select_relevant_passage(abstract, terms, max_chars=900)
                if abstract
                else f"Scholarly work indexed in OpenAlex ({venue or 'preprint/journal'}).",
                agent="Paper & PDF Agent",
            )
        )
    return results


async def search_crossref(
    client: httpx.AsyncClient, query: str, limit: int = 6
) -> list[EvidenceSource]:
    terms = _extract_core_terms(query, max_terms=6)
    clean_query = " ".join(terms) or query
    url = "https://api.crossref.org/works"
    params = {
        "query.bibliographic": clean_query,
        "rows": limit,
        "sort": "relevance",
        "select": "title,URL,DOI,author,issued,container-title,abstract,is-referenced-by-count,link",
    }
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
        abstract = _clean_text(item.get("abstract"))
        # Strict check: Crossref returns noisy results on broad terms
        if _term_match_ratio(f"{title} {abstract}", terms) < 0.45:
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
                excerpt=_select_relevant_passage(abstract, terms, max_chars=900)
                if abstract
                else f"Published in {venue or 'scholarly literature'} (DOI: {item.get('DOI', 'n/a')}).",
                agent="Paper & PDF Agent",
            )
        )
    return results


async def search_semantic_scholar(
    client: httpx.AsyncClient, query: str, limit: int = 6
) -> list[EvidenceSource]:
    terms = _extract_core_terms(query, max_terms=6)
    clean_query = " ".join(terms) or query
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": clean_query,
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
        abstract = _clean_text(item.get("abstract"))
        if _term_match_ratio(f"{title} {abstract}", terms) < 0.34:
            continue
        oa_pdf = (item.get("openAccessPdf") or {}).get("url")
        authors = [_clean_text(a.get("name")) for a in (item.get("authors") or [])[:6] if a.get("name")]
        doi = (item.get("externalIds") or {}).get("DOI")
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
                excerpt=_select_relevant_passage(abstract, terms, max_chars=900)
                if abstract
                else f"Indexed on Semantic Scholar ({item.get('venue') or 'paper'}).",
                agent="Paper & PDF Agent",
            )
        )
    return results


async def gather_papers(
    queries: list[str],
    depth: str = "thorough",
) -> list[EvidenceSource]:
    """Run precision scholarly searches across providers and extract relevant PDF passages."""
    per_provider = 8 if depth == "thorough" else 4
    primary_query = queries[0]
    secondary_query = queries[1] if len(queries) > 1 else primary_query
    terms = _extract_core_terms(primary_query, max_terms=6)

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, application/xml, */*"}
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        tasks = [
            search_arxiv(client, primary_query, limit=per_provider),
            search_openalex(client, primary_query, limit=per_provider),
            search_crossref(client, secondary_query, limit=max(3, per_provider - 1)),
            search_semantic_scholar(client, primary_query, limit=max(3, per_provider - 1)),
        ]
        if depth == "thorough" and secondary_query != primary_query:
            tasks.append(search_arxiv(client, secondary_query, limit=4))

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

        # Prioritize papers matching title terms before selecting PDFs to download
        merged.sort(
            key=lambda s: (
                _term_match_ratio(s.title, terms),
                _term_match_ratio(s.excerpt, terms),
                1 if s.pdf_url else 0,
                min((s.citation_count or 0) / 500.0, 1.0),
            ),
            reverse=True,
        )

        # Extract query-relevant text from top open-access PDFs in parallel
        pdf_candidates = [s for s in merged if s.pdf_url][: (4 if depth == "thorough" else 2)]
        if pdf_candidates:
            extracted = await asyncio.gather(
                *[
                    extract_pdf_preview(
                        client,
                        s.pdf_url,  # type: ignore[arg-type]
                        terms=terms,
                        max_pages=settings.pdf_max_pages if depth == "thorough" else 3,
                    )
                    for s in pdf_candidates
                ],
                return_exceptions=True,
            )
            for source, result in zip(pdf_candidates, extracted):
                if isinstance(result, tuple):
                    preview, focused_excerpt = result
                    if preview:
                        source.full_text_preview = preview
                        source.pdf_extracted = True
                        if focused_excerpt and len(focused_excerpt) >= 120:
                            source.excerpt = focused_excerpt

        return merged[: (14 if depth == "thorough" else 8)]
