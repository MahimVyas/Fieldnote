"""YouTube video search and real transcript extraction tool.

Searches live YouTube results with zero API keys required, filters results by
topical relevance to the research question, and pulls real timestamped
transcripts using youtube-transcript-api.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from typing import Any
from urllib.parse import quote_plus

import httpx

from ..config import settings
from ..models import EvidenceSource, TranscriptSnippet

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "what", "how", "why",
    "are", "was", "were", "have", "has", "had", "into", "about", "does", "can",
    "will", "would", "could", "should", "best", "explain", "explained", "give",
    "find", "need", "want", "please", "help", "over", "between", "using", "use",
    "tutorial", "lecture", "deep", "dive", "video", "youtube", "course", "full",
}


def _core_terms(query: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-\+]{1,}", query):
        low = tok.lower()
        if low in STOPWORDS or len(low) < 2 or low in seen:
            continue
        if len(low) == 2 and not tok.isupper() and low not in {"ai", "ml", "rl", "os", "db"}:
            continue
        seen.add(low)
        out.append(low)
    return out[:6]


def _overlap_score(text: str, terms: list[str]) -> float:
    if not terms:
        return 1.0
    low = text.lower()
    hits = sum(1 for t in terms if t in low)
    return hits / len(terms)


def _extract_initial_data(html: str) -> dict[str, Any] | None:
    patterns = [
        r"var ytInitialData = (\{.*?\});</script>",
        r"window\[\"ytInitialData\"\] = (\{.*?\});",
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except Exception:
                continue
    return None


def _text_from_runs(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    if "simpleText" in node:
        return str(node["simpleText"])
    if "runs" in node and isinstance(node["runs"], list):
        return "".join(str(r.get("text", "")) for r in node["runs"]).strip()
    return ""


async def search_youtube_videos(query: str, limit: int = 8) -> list[dict[str, Any]]:
    url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    try:
        async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
            resp = await client.get(url, timeout=settings.http_timeout_seconds)
            resp.raise_for_status()
            html = resp.text
    except Exception:
        return []

    data = _extract_initial_data(html)
    if not data:
        return []

    videos: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _walk(obj: Any) -> None:
        if len(videos) >= limit:
            return
        if isinstance(obj, dict):
            if "videoRenderer" in obj and isinstance(obj["videoRenderer"], dict):
                vr = obj["videoRenderer"]
                vid = vr.get("videoId")
                title = _text_from_runs(vr.get("title"))
                if vid and title and vid not in seen_ids:
                    seen_ids.add(vid)
                    channel = _text_from_runs(vr.get("ownerText")) or _text_from_runs(vr.get("longBylineText"))
                    duration = _text_from_runs(vr.get("lengthText"))
                    snippet = (
                        _text_from_runs(vr.get("detailedMetadataSnippets", [{}])[0].get("snippetText"))
                        if vr.get("detailedMetadataSnippets")
                        else ""
                    )
                    if not snippet:
                        snippet = _text_from_runs(vr.get("descriptionSnippet"))
                    published = _text_from_runs(vr.get("publishedTimeText"))
                    videos.append(
                        {
                            "video_id": vid,
                            "title": title,
                            "url": f"https://www.youtube.com/watch?v={vid}",
                            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                            "channel": channel or "YouTube",
                            "duration": duration or None,
                            "description": snippet,
                            "published": published,
                        }
                    )
                return
            for value in obj.values():
                _walk(value)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    _walk(data)
    return videos


def fetch_transcript_sync(video_id: str, max_snippets: int = 80) -> list[TranscriptSnippet]:
    """Fetch real timestamped YouTube transcript (supports v1.x and v0.x API)."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        return []

    raw_items: list[Any] = []
    try:
        api = YouTubeTranscriptApi()
        if hasattr(api, "fetch"):
            fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
            raw_items = list(fetched)
        elif hasattr(YouTubeTranscriptApi, "get_transcript"):
            raw_items = YouTubeTranscriptApi.get_transcript(video_id, languages=["en", "en-US", "en-GB"])
    except Exception:
        try:
            api = YouTubeTranscriptApi()
            if hasattr(api, "list"):
                tlist = api.list(video_id)
                first = next(iter(tlist), None)
                if first:
                    raw_items = list(first.fetch())
        except Exception:
            return []

    snippets: list[TranscriptSnippet] = []
    for item in raw_items[:max_snippets]:
        if isinstance(item, dict):
            text = str(item.get("text", "")).strip()
            start = float(item.get("start", 0.0))
            duration = float(item.get("duration", 0.0))
        else:
            text = str(getattr(item, "text", "")).strip()
            start = float(getattr(item, "start", 0.0))
            duration = float(getattr(item, "duration", 0.0))
        text = re.sub(r"\s+", " ", text)
        if text:
            snippets.append(TranscriptSnippet(start=start, duration=duration, text=text))
    return snippets


async def fetch_full_transcript(video_id: str, max_snippets: int = 500) -> list[TranscriptSnippet]:
    return await asyncio.to_thread(fetch_transcript_sync, video_id, max_snippets)


async def gather_youtube(
    queries: list[str],
    depth: str = "thorough",
) -> list[EvidenceSource]:
    target_limit = 6 if depth == "thorough" else 3
    fetch_limit = target_limit + 5
    terms = _core_terms(queries[0])

    search_batches = await asyncio.gather(
        *[search_youtube_videos(q, limit=fetch_limit) for q in queries[:2]],
        return_exceptions=True,
    )
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for batch in search_batches:
        if isinstance(batch, Exception):
            continue
        for v in batch:
            if v["video_id"] not in seen:
                seen.add(v["video_id"])
                candidates.append(v)

    if not candidates:
        return []

    # Rank and filter candidates strictly by topical match before fetching transcripts
    scored_videos: list[tuple[float, dict[str, Any]]] = []
    for v in candidates:
        title_score = _overlap_score(v["title"], terms)
        desc_score = _overlap_score(v["description"] or "", terms)
        combined = title_score * 0.72 + desc_score * 0.28
        if combined >= 0.25 or not terms:
            scored_videos.append((combined, v))

    scored_videos.sort(key=lambda pair: pair[0], reverse=True)
    videos = [v for _, v in scored_videos[:target_limit]]
    if not videos:
        return []

    # Fetch real transcripts in parallel
    transcript_results = await asyncio.gather(
        *[fetch_full_transcript(v["video_id"], max_snippets=70 if depth == "thorough" else 30) for v in videos],
        return_exceptions=True,
    )

    sources: list[EvidenceSource] = []
    for video, snippets in zip(videos, transcript_results):
        valid_snippets = snippets if isinstance(snippets, list) else []
        transcript_text = " ".join(s.text for s in valid_snippets)
        transcript_text = re.sub(r"\s+", " ", transcript_text).strip()
        excerpt = (
            transcript_text[:900]
            if transcript_text
            else (video["description"] or f"YouTube video by {video['channel']}.")
        )
        sid = f"yt_{hashlib.sha1(video['video_id'].encode('utf-8')).hexdigest()[:12]}"
        sources.append(
            EvidenceSource(
                id=sid,
                kind="youtube",
                title=video["title"],
                url=video["url"],
                video_id=video["video_id"],
                thumbnail_url=video["thumbnail_url"],
                channel=video["channel"],
                duration=video["duration"],
                provider="YouTube + Transcript" if valid_snippets else "YouTube",
                reliability="video_transcript" if valid_snippets else "web_context",
                excerpt=excerpt,
                full_text_preview=transcript_text[:6000] if transcript_text else None,
                transcript_available=bool(valid_snippets),
                transcript_snippets=valid_snippets[:40],
                agent="YouTube & Transcript Agent",
            )
        )
    return sources
