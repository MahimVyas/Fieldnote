"""Local & user-uploaded document search and parsing (.pdf, .md, .txt)."""

from __future__ import annotations

import asyncio
import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader

from ..config import settings
from ..models import DocumentItem, EvidenceSource

ALLOWED_EXTENSIONS = {".pdf", ".md", ".txt", ".markdown"}


def list_documents(docs_dir: Path | None = None) -> list[DocumentItem]:
    directory = docs_dir or settings.docs_dir
    if not directory.exists():
        return []
    items: list[DocumentItem] = []
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.suffix.lower() not in ALLOWED_EXTENSIONS:
            continue
        stat = path.stat()
        items.append(
            DocumentItem(
                filename=path.name,
                size_bytes=stat.st_size,
                extension=path.suffix.lower().lstrip("."),
                modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            )
        )
    return items


def _read_file_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        parts = []
        for page in reader.pages[:15]:
            txt = page.extract_text() or ""
            if txt.strip():
                parts.append(re.sub(r"\s+", " ", txt).strip())
        return "\n\n".join(parts)
    return path.read_text(encoding="utf-8", errors="ignore")


def _score_terms(text: str, terms: set[str]) -> float:
    if not terms:
        return 0.0
    lower = text.lower()
    hits = sum(1 for t in terms if t in lower)
    return hits / max(len(terms), 1)


async def gather_local_files(
    question: str,
    docs_dir: Path | None = None,
    limit: int = 5,
) -> list[EvidenceSource]:
    directory = docs_dir or settings.docs_dir
    if not directory.exists():
        return []

    terms = {
        tok
        for tok in re.findall(r"[a-zA-Z0-9]{3,}", question.lower())
        if tok not in {"the", "and", "for", "with", "that", "this", "from", "what", "how", "why", "are"}
    }

    def _scan() -> list[EvidenceSource]:
        matches: list[tuple[float, EvidenceSource]] = []
        for path in directory.iterdir():
            if not path.is_file() or path.suffix.lower() not in ALLOWED_EXTENSIONS:
                continue
            try:
                text = _read_file_text(path)
            except Exception:
                continue
            if not text.strip():
                continue
            score = _score_terms(f"{path.name}\n{text}", terms)
            if terms and score <= 0.0:
                continue
            sid = f"file_{hashlib.sha1(path.name.encode('utf-8')).hexdigest()[:12]}"
            is_pdf = path.suffix.lower() == ".pdf"
            matches.append(
                (
                    score,
                    EvidenceSource(
                        id=sid,
                        kind="files",
                        title=path.name,
                        url=f"/api/documents/{path.name}",
                        pdf_url=f"/api/documents/{path.name}" if is_pdf else None,
                        provider="Local PDF" if is_pdf else "Local Document",
                        reliability="primary_file",
                        excerpt=re.sub(r"\s+", " ", text)[:900],
                        full_text_preview=text[:6000],
                        pdf_extracted=is_pdf,
                        relevance_score=round(min(1.0, score), 3),
                        agent="Document Reader Agent",
                    ),
                )
            )
        matches.sort(key=lambda pair: pair[0], reverse=True)
        return [src for _, src in matches[:limit]]

    return await asyncio.to_thread(_scan)
