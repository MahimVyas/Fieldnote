"""FastAPI server for Fieldnote's LangGraph multi-agent research backend."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse

from .config import settings
from .graph import run_research_graph
from .llm import get_llm_status
from .models import (
    AgentStep,
    DocumentItem,
    HealthResponse,
    ResearchRequest,
    ResearchRun,
    ResearchRunSummary,
    ToolEvent,
    TranscriptSnippet,
)
from .store import RunStore
from .tools.files import ALLOWED_EXTENSIONS, list_documents
from .tools.youtube import fetch_full_transcript

APP_VERSION = "2.0.0"
STARTED_AT = time.time()

app = FastAPI(
    title="Fieldnote Multi-Agent Research API",
    version=APP_VERSION,
    description="LangChain + LangGraph backend retrieving real papers, PDFs, YouTube transcripts, docs, and web evidence.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

store = RunStore(settings.db_file, max_runs=settings.max_saved_runs)
active_runs: dict[str, ResearchRun] = {}
run_events: dict[str, list[dict[str, Any]]] = {}
run_waiters: dict[str, list[asyncio.Queue[dict[str, Any] | None]]] = defaultdict(list)
rate_buckets: dict[str, list[float]] = defaultdict(list)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_rate_limit(request: Request) -> None:
    now = time.time()
    ip = request.client.host if request.client else "unknown"
    window = [t for t in rate_buckets[ip] if t > now - 60.0]
    window.append(now)
    rate_buckets[ip] = window
    if len(window) > settings.rate_limit_per_minute:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please retry in a minute.")


def _broadcast(run_id: str, event_type: str, data: dict[str, Any]) -> None:
    envelope = {"type": event_type, "data": data}
    run_events.setdefault(run_id, []).append(envelope)
    for queue in list(run_waiters.get(run_id, [])):
        queue.put_nowait(envelope)


def _close_waiters(run_id: str) -> None:
    for queue in list(run_waiters.get(run_id, [])):
        queue.put_nowait(None)


def _search_provider_name() -> str:
    if settings.tavily_api_key:
        return "tavily"
    if settings.searxng_url:
        return "searxng"
    return "duckduckgo+wikipedia"


async def _execute_run(run: ResearchRun) -> None:
    run.status = "running"
    _broadcast(run.id, "status", {"status": "running", "run_id": run.id})

    async def emit(event_type: str, payload: dict[str, Any]) -> None:
        if event_type == "agent":
            step = AgentStep.model_validate(payload)
            idx = next((i for i, a in enumerate(run.agents) if a.node == step.node), None)
            if idx is None:
                run.agents.append(step)
            else:
                run.agents[idx] = step
            _broadcast(run.id, "agent", step.model_dump())
        elif event_type == "tool":
            ev = ToolEvent.model_validate(payload)
            idx = next((i for i, t in enumerate(run.tool_events) if t.id == ev.id), None)
            if idx is None:
                run.tool_events.append(ev)
            else:
                run.tool_events[idx] = ev
            _broadcast(run.id, "tool", ev.model_dump())

    try:
        final_state = await run_research_graph(
            question=run.question,
            requested_sources=run.requested_sources,
            depth=run.depth,
            emit=emit,
        )
        run.plan_queries = final_state.get("plan_queries", {})
        run.sources = final_state.get("ranked_sources", [])
        run.brief = final_state.get("brief")
        run.errors = list(final_state.get("errors", []))
        run.status = "completed" if run.brief is not None else "failed"
    except Exception as exc:
        run.status = "failed"
        run.errors.append(str(exc))
    finally:
        run.completed_at = _now_iso()
        store.save(run)
        _broadcast(run.id, "complete", run.model_dump())
        _close_waiters(run.id)
        active_runs.pop(run.id, None)


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {
        "service": "fieldnote-backend",
        "version": APP_VERSION,
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    provider, model = get_llm_status()
    return HealthResponse(
        status="ok",
        service="fieldnote-backend",
        version=APP_VERSION,
        uptime_seconds=int(time.time() - STARTED_AT),
        llm_provider=provider,
        llm_model=model,
        search_provider=_search_provider_name(),
        active_runs=len(active_runs),
        saved_runs=store.count(),
        documents_count=len(list_documents()),
    )


@app.post("/api/runs", response_model=ResearchRun, status_code=202)
async def create_run(body: ResearchRequest, request: Request) -> ResearchRun:
    _check_rate_limit(request)
    question = re.sub(r"\s+", " ", body.question).strip()
    if len(question) < 4:
        raise HTTPException(status_code=400, detail="Please enter a more specific research question.")
    if len(question) > settings.max_question_length:
        raise HTTPException(status_code=400, detail="Question exceeds maximum length.")
    if not body.sources:
        raise HTTPException(status_code=400, detail="Select at least one source type.")

    run = ResearchRun(
        id=str(uuid.uuid4()),
        question=question,
        requested_sources=list(dict.fromkeys(body.sources)),
        depth=body.depth,
        status="queued",
        created_at=_now_iso(),
    )
    active_runs[run.id] = run
    run_events[run.id] = []
    store.save(run)
    asyncio.create_task(_execute_run(run))
    return run


@app.get("/api/runs", response_model=list[ResearchRunSummary])
async def list_runs() -> list[ResearchRunSummary]:
    return store.list_summaries(limit=100)


@app.get("/api/runs/{run_id}", response_model=ResearchRun)
async def get_run(run_id: str) -> ResearchRun:
    if run_id in active_runs:
        return active_runs[run_id]
    run = store.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found.")
    return run


@app.get("/api/runs/{run_id}/events")
async def stream_run_events(run_id: str) -> StreamingResponse:
    if run_id not in active_runs:
        existing = store.get(run_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Research run not found.")

        async def _replay_done() -> AsyncIterator[str]:
            payload = json.dumps({"type": "complete", "data": existing.model_dump()})
            yield f"data: {payload}\n\n"

        return StreamingResponse(_replay_done(), media_type="text/event-stream")

    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    run_waiters[run_id].append(queue)

    async def _event_gen() -> AsyncIterator[str]:
        try:
            for prev in list(run_events.get(run_id, [])):
                yield f"data: {json.dumps(prev)}\n\n"
            while True:
                item = await asyncio.wait_for(queue.get(), timeout=25.0)
                if item is None:
                    break
                yield f"data: {json.dumps(item)}\n\n"
        except asyncio.TimeoutError:
            yield ": keep-alive\n\n"
        finally:
            if queue in run_waiters.get(run_id, []):
                run_waiters[run_id].remove(queue)

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/runs/{run_id}/export")
async def export_run(run_id: str, format: str = "md"):
    run = active_runs.get(run_id) or store.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found.")
    short = run_id[:8]
    if format == "json":
        return JSONResponse(
            content=run.model_dump(),
            headers={"Content-Disposition": f'attachment; filename="fieldnote-{short}.json"'},
        )
    markdown = run.brief.markdown if run.brief else f"# {run.question}\n\n_No brief available._"
    return PlainTextResponse(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="fieldnote-{short}.md"'},
    )


@app.delete("/api/runs/{run_id}", status_code=204)
async def delete_run(run_id: str) -> None:
    active_runs.pop(run_id, None)
    run_events.pop(run_id, None)
    deleted = store.delete(run_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Research run not found.")


@app.get("/api/youtube/{video_id}/transcript", response_model=list[TranscriptSnippet])
async def get_youtube_transcript(video_id: str) -> list[TranscriptSnippet]:
    if not re.match(r"^[A-Za-z0-9_-]{6,20}$", video_id):
        raise HTTPException(status_code=400, detail="Invalid YouTube video ID.")
    snippets = await fetch_full_transcript(video_id, max_snippets=600)
    if not snippets:
        raise HTTPException(status_code=404, detail="Transcript unavailable for this video.")
    return snippets


@app.get("/api/documents", response_model=list[DocumentItem])
async def get_documents() -> list[DocumentItem]:
    return list_documents()


@app.post("/api/documents/upload", response_model=DocumentItem, status_code=201)
async def upload_document(file: UploadFile = File(...)) -> DocumentItem:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")
    safe_name = Path(file.filename).name
    suffix = Path(safe_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: .pdf, .md, .txt",
        )
    content = await file.read()
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File exceeds maximum upload size (15 MB).")
    docs_dir = settings.docs_dir
    docs_dir.mkdir(parents=True, exist_ok=True)
    dest = (docs_dir / safe_name).resolve()
    if docs_dir not in dest.parents:
        raise HTTPException(status_code=400, detail="Invalid file path.")
    dest.write_bytes(content)
    stat = dest.stat()
    return DocumentItem(
        filename=safe_name,
        size_bytes=stat.st_size,
        extension=suffix.lstrip("."),
        modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
    )


@app.get("/api/documents/{filename}")
async def download_document(filename: str):
    safe_name = Path(filename).name
    docs_dir = settings.docs_dir
    target = (docs_dir / safe_name).resolve()
    if docs_dir not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Document not found.")
    return FileResponse(path=str(target), filename=safe_name)


@app.delete("/api/documents/{filename}", status_code=204)
async def delete_document(filename: str) -> None:
    safe_name = Path(filename).name
    docs_dir = settings.docs_dir
    target = (docs_dir / safe_name).resolve()
    if docs_dir not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Document not found.")
    target.unlink()
