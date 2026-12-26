"""LangGraph StateGraph multi-agent research pipeline.

Graph topology:
    START -> planner --(fan-out)--> papers_agent   --\
                       (fan-out)--> youtube_agent  ---+-> reviewer -> synthesizer -> END
                       (fan-out)--> docs_web_agent --/
                       (fan-out)--> files_agent    -/
"""

from __future__ import annotations

import json
import operator
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, Awaitable, Callable, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from .llm import build_chat_model
from .models import (
    AgentStep,
    DepthKind,
    EvidenceSource,
    KeyFinding,
    ResearchBrief,
    SelfTestItem,
    SourceKind,
    ToolEvent,
)
from .tools.docs import gather_docs_and_web
from .tools.files import gather_local_files
from .tools.papers import gather_papers
from .tools.youtube import gather_youtube

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "what", "how", "why",
    "are", "was", "were", "have", "has", "had", "into", "about", "does", "can",
    "will", "would", "could", "should", "best", "explain", "give", "find", "me",
    "need", "want", "please", "help", "over", "between", "using", "use", "used",
}

RELIABILITY_WEIGHT = {
    "scholarly": 0.30,
    "official_docs": 0.25,
    "primary_file": 0.28,
    "video_transcript": 0.18,
    "web_context": 0.12,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_json_block(text: str) -> dict[str, Any] | None:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        brace_start = text.find("{")
        brace_end = text.rfind("}")
        if brace_start != -1 and brace_end > brace_start:
            text = text[brace_start : brace_end + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _keywords(question: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-\+]{1,}", question)
    seen: set[str] = set()
    out: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in STOPWORDS or len(low) < 3 or low in seen:
            continue
        seen.add(low)
        out.append(tok)
    return out


def _heuristic_plan(question: str) -> dict[str, list[str]]:
    clean = re.sub(r"\s+", " ", question).strip()
    kws = _keywords(clean)
    core = " ".join(kws[:6]) or clean
    tight = " ".join(kws[:4]) or core
    return {
        "papers": [core, tight],
        "youtube": [f"{core} explained", core],
        "docs": [f"{core} documentation", core],
        "web": [core],
    }


def _score_source(question: str, source: EvidenceSource) -> float:
    kws = [k.lower() for k in _keywords(question)]
    if not kws:
        return 0.5
    title_low = source.title.lower()
    body_low = f"{source.excerpt} {source.full_text_preview or ''}".lower()

    # Title match matters most for true topical precision
    title_hits = sum(1 for t in kws if t in title_low)
    title_cov = title_hits / len(kws)

    body_hits = sum(1 for t in kws if t in body_low)
    body_cov = body_hits / len(kws)

    # Exact bigram phrase match bonus (e.g., "flash attention", "server components")
    bigrams = [f"{kws[i]} {kws[i + 1]}" for i in range(len(kws) - 1)]
    phrase_bonus = 0.0
    if bigrams:
        phrase_hits = sum(1 for bg in bigrams if bg in title_low or bg in body_low)
        phrase_bonus = min(0.16, (phrase_hits / len(bigrams)) * 0.16)

    rel_weight = RELIABILITY_WEIGHT.get(source.reliability, 0.1) * 0.55
    depth_bonus = 0.08 if (source.pdf_extracted or source.transcript_available) else (0.04 if source.full_text_preview else 0.0)
    citation_bonus = min(0.06, ((source.citation_count or 0) / 800.0) * 0.06)

    # Penalize sources that barely touch the topic at all
    raw_score = title_cov * 0.44 + body_cov * 0.30 + phrase_bonus + rel_weight + depth_bonus + citation_bonus
    if title_hits == 0 and body_cov < 0.34:
        raw_score *= 0.4
    return round(min(1.0, raw_score), 3)


def _format_brief_markdown(question: str, brief: ResearchBrief, sources: list[EvidenceSource]) -> str:
    lines = [
        f"# {brief.title}",
        "",
        f"> **Research Question:** {question}",
        f"> **Synthesis:** `{brief.synthesis_engine}`"
        + (f" (`{brief.synthesis_model}`)" if brief.synthesis_model else "")
        + f" · **Sources:** {len(sources)} · **Grounded Citations:** {brief.grounded_citation_count}",
        "",
        "## AI Summary",
        "",
        brief.summary,
        "",
    ]
    if brief.summary_bullets:
        for bullet in brief.summary_bullets:
            lines.append(f"- {bullet}")
        lines.append("")
    if brief.findings:
        lines.extend(["## Key Findings", ""])
        for f in brief.findings:
            cites = " ".join(f"[{c}]" for c in f.citations)
            lines.append(f"- {f.claim} {cites} _({f.confidence} confidence)_".strip())
        lines.append("")
    if brief.takeaways:
        lines.extend(["## Actionable Takeaways", ""])
        for t in brief.takeaways:
            lines.append(f"- {t}")
        lines.append("")
    if brief.gaps:
        lines.extend(["## Evidence Gaps & Caveats", ""])
        for g in brief.gaps:
            lines.append(f"- {g}")
        lines.append("")
    if brief.follow_up_questions:
        lines.extend(["## Suggested Follow-up Questions", ""])
        for q in brief.follow_up_questions:
            lines.append(f"- {q}")
        lines.append("")
    if sources:
        lines.extend(["## Sources", ""])
        for idx, s in enumerate(sources, start=1):
            meta = [s.provider]
            if s.year:
                meta.append(str(s.year))
            if s.pdf_extracted:
                meta.append("PDF extracted")
            elif s.pdf_url:
                meta.append("PDF available")
            if s.transcript_available:
                meta.append("Transcript extracted")
            lines.append(f"{idx}. [{s.title}]({s.url}) — {', '.join(meta)}")
            if s.pdf_url and s.pdf_url != s.url:
                lines.append(f"   - Direct PDF: {s.pdf_url}")
    return "\n".join(lines).strip()


def _extractive_brief(question: str, sources: list[EvidenceSource]) -> ResearchBrief:
    """Deterministic, citation-traceable brief over real retrieved sources when no LLM key is set."""
    findings: list[KeyFinding] = []
    takeaways: list[str] = []
    cited_indices: set[int] = set()

    terms = {k.lower() for k in _keywords(question)}
    sentence_candidates: list[tuple[float, str, int, EvidenceSource]] = []

    for idx, src in enumerate(sources[:12], start=1):
        pool = src.full_text_preview or src.excerpt
        for raw_sent in re.split(r"(?<=[.!?])\s+", pool):
            sent = raw_sent.strip()
            if len(sent) < 45 or len(sent) > 320:
                continue
            low = sent.lower()
            hits = sum(1 for t in terms if t in low)
            score = hits + (0.5 if src.reliability == "scholarly" else 0.0) + (0.4 if src.pdf_extracted else 0.0)
            sentence_candidates.append((score, sent, idx, src))

    sentence_candidates.sort(key=lambda item: item[0], reverse=True)
    seen_sent: set[str] = set()
    for _, sent, idx, src in sentence_candidates:
        norm = re.sub(r"\W+", "", sent.lower())[:60]
        if norm in seen_sent:
            continue
        seen_sent.add(norm)
        cited_indices.add(idx)
        conf = "high" if src.reliability in ("scholarly", "primary_file") else ("medium" if src.reliability in ("official_docs", "video_transcript") else "low")
        findings.append(KeyFinding(claim=sent, citations=[idx], confidence=conf))  # type: ignore[arg-type]
        if len(findings) >= 6:
            break

    pdf_count = sum(1 for s in sources if s.pdf_url)
    yt_count = sum(1 for s in sources if s.kind == "youtube")
    tx_count = sum(1 for s in sources if s.transcript_available)
    doc_count = sum(1 for s in sources if s.kind == "docs")

    summary_parts = [
        f"Retrieved {len(sources)} unique sources across the internet for \"{question}\""
        f" — including {pdf_count} paper(s) with open-access PDFs, {yt_count} YouTube video(s)"
        f" ({tx_count} with extracted transcripts), and {doc_count} documentation page(s)."
    ]
    if findings:
        summary_parts.append(
            "Below is an extractive, citation-locked synthesis directly from the retrieved excerpts. "
            "Configure any LLM API key (OpenRouter, OpenAI, Anthropic, Gemini, or Ollama) on the backend "
            "for full multi-source reasoning and comparative analysis."
        )

    if pdf_count:
        takeaways.append(f"Review the {pdf_count} linked open-access PDF(s) for full methodology, benchmarks, and equations.")
    if tx_count:
        takeaways.append(f"Inspect the timestamped transcripts extracted from {tx_count} YouTube video(s) for walkthrough context.")
    if doc_count:
        takeaways.append(f"Cross-check implementation details against the {doc_count} official documentation source(s).")

    gaps = []
    if not any(s.kind == "papers" for s in sources):
        gaps.append("No scholarly papers were matched; try broader academic terminology.")
    if not tx_count and yt_count:
        gaps.append("Matched YouTube videos did not expose English captions/transcripts.")
    gaps.append("Extractive mode quotes retrieved passages verbatim without cross-paper LLM reasoning.")

    follow_ups = [
        f"What are the primary limitations or trade-offs of {question}?",
        f"Compare the top research papers and real-world implementations for {question}.",
        f"What benchmarks and evaluation metrics are standard for {question}?",
    ]

    summary_bullets: list[str] = []
    for f in findings[:5]:
        cites = " ".join(f"[{c}]" for c in f.citations)
        summary_bullets.append(f"{f.claim} {cites}".strip())
    if not summary_bullets:
        summary_bullets.append(
            f"Collected {len(sources)} unique source(s) covering papers, videos, docs, and web results."
        )

    brief = ResearchBrief(
        title=question[:96],
        summary=" ".join(summary_parts),
        summary_bullets=summary_bullets,
        findings=findings,
        takeaways=takeaways,
        gaps=gaps,
        follow_up_questions=follow_ups,
        self_test=[],
        synthesis_engine="extractive",
        synthesis_model=None,
        grounded_citation_count=len(cited_indices),
    )
    brief.markdown = _format_brief_markdown(question, brief, sources)
    return brief


class GraphState(TypedDict):
    question: str
    requested_sources: list[SourceKind]
    depth: DepthKind
    plan_queries: dict[str, list[str]]
    raw_sources: Annotated[list[EvidenceSource], operator.add]
    ranked_sources: list[EvidenceSource]
    brief: ResearchBrief | None
    errors: Annotated[list[str], operator.add]


async def run_research_graph(
    question: str,
    requested_sources: list[SourceKind],
    depth: DepthKind,
    emit: EventCallback,
) -> dict[str, Any]:
    """Compile and execute the LangGraph multi-agent research workflow."""
    source_set = set(requested_sources)

    async def _emit_agent(step: AgentStep) -> None:
        await emit("agent", step.model_dump())

    async def _emit_tool(event: ToolEvent) -> None:
        await emit("tool", event.model_dump())

    async def planner_node(state: GraphState) -> dict[str, Any]:
        started = time.perf_counter()
        step = AgentStep(
            name="Query Planner",
            node="planner",
            status="running",
            started_at=_now_iso(),
        )
        await _emit_agent(step)
        tool_ev = ToolEvent(
            id=f"tool_{uuid.uuid4().hex[:8]}",
            agent="Query Planner",
            tool="decompose_research_question",
            input_summary=state["question"][:120],
            status="running",
            timestamp=_now_iso(),
        )
        await _emit_tool(tool_ev)

        plan = _heuristic_plan(state["question"])
        llm = build_chat_model(temperature=0.1)
        planner_note = "Heuristic query decomposition"
        if llm.client is not None:
            try:
                sys_msg = SystemMessage(
                    content=(
                        "You are a senior research strategist. Decompose the user's question into "
                        "concise, high-signal search queries tailored for each source type. "
                        "Respond with strict JSON ONLY with keys: papers, youtube, docs, web. "
                        "Each key maps to an array of 2 short query strings."
                    )
                )
                hum_msg = HumanMessage(content=f"Research question: {state['question']}")
                reply = await llm.client.ainvoke([sys_msg, hum_msg])
                parsed = _extract_json_block(str(reply.content))
                if parsed:
                    for key in ("papers", "youtube", "docs", "web"):
                        val = parsed.get(key)
                        if isinstance(val, list) and val:
                            cleaned = [str(x).strip() for x in val if str(x).strip()][:2]
                            if cleaned:
                                plan[key] = cleaned
                    planner_note = f"Planned via {llm.provider} ({llm.model_name})"
            except Exception:
                planner_note = "Heuristic fallback (LLM planner unavailable)"

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        tool_ev.status = "completed"
        tool_ev.output_summary = planner_note
        tool_ev.duration_ms = elapsed_ms
        await _emit_tool(tool_ev)

        step.status = "completed"
        step.summary = planner_note
        step.queries = list({q for qs in plan.values() for q in qs})[:6]
        step.duration_ms = elapsed_ms
        step.completed_at = _now_iso()
        await _emit_agent(step)
        return {"plan_queries": plan}

    async def papers_node(state: GraphState) -> dict[str, Any]:
        if "papers" not in source_set:
            await _emit_agent(AgentStep(name="Paper & PDF Agent", node="papers_agent", source_kind="papers", status="skipped"))
            return {"raw_sources": []}

        started = time.perf_counter()
        queries = state["plan_queries"].get("papers", [state["question"]])
        await _emit_agent(AgentStep(
            name="Paper & PDF Agent", node="papers_agent", source_kind="papers",
            status="running", queries=queries, started_at=_now_iso(),
        ))
        tool_ev = ToolEvent(
            id=f"tool_{uuid.uuid4().hex[:8]}",
            agent="Paper & PDF Agent",
            tool="arxiv + openalex + crossref + pypdf",
            input_summary=queries[0][:120],
            status="running",
            timestamp=_now_iso(),
        )
        await _emit_tool(tool_ev)

        try:
            items = await gather_papers(queries, depth=state["depth"])
            pdf_extracted = sum(1 for s in items if s.pdf_extracted)
            pdf_links = sum(1 for s in items if s.pdf_url)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            summary = f"{len(items)} papers ({pdf_links} PDFs, {pdf_extracted} parsed)"
            tool_ev.status = "completed"
            tool_ev.output_summary = summary
            tool_ev.duration_ms = elapsed_ms
            await _emit_tool(tool_ev)
            await _emit_agent(AgentStep(
                name="Paper & PDF Agent", node="papers_agent", source_kind="papers",
                status="completed", summary=summary, sources_found=len(items),
                queries=queries, duration_ms=elapsed_ms, completed_at=_now_iso(),
            ))
            return {"raw_sources": items}
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            msg = f"Paper & PDF Agent failed: {exc}"
            tool_ev.status = "failed"
            tool_ev.output_summary = str(exc)[:140]
            tool_ev.duration_ms = elapsed_ms
            await _emit_tool(tool_ev)
            await _emit_agent(AgentStep(
                name="Paper & PDF Agent", node="papers_agent", source_kind="papers",
                status="failed", error=str(exc)[:200], duration_ms=elapsed_ms, completed_at=_now_iso(),
            ))
            return {"raw_sources": [], "errors": [msg]}

    async def youtube_node(state: GraphState) -> dict[str, Any]:
        if "youtube" not in source_set:
            await _emit_agent(AgentStep(name="YouTube & Transcript Agent", node="youtube_agent", source_kind="youtube", status="skipped"))
            return {"raw_sources": []}

        started = time.perf_counter()
        queries = state["plan_queries"].get("youtube", [state["question"]])
        await _emit_agent(AgentStep(
            name="YouTube & Transcript Agent", node="youtube_agent", source_kind="youtube",
            status="running", queries=queries, started_at=_now_iso(),
        ))
        tool_ev = ToolEvent(
            id=f"tool_{uuid.uuid4().hex[:8]}",
            agent="YouTube & Transcript Agent",
            tool="youtube_search + transcript_api",
            input_summary=queries[0][:120],
            status="running",
            timestamp=_now_iso(),
        )
        await _emit_tool(tool_ev)

        try:
            items = await gather_youtube(queries, depth=state["depth"])
            tx_count = sum(1 for s in items if s.transcript_available)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            summary = f"{len(items)} videos ({tx_count} transcripts)"
            tool_ev.status = "completed"
            tool_ev.output_summary = summary
            tool_ev.duration_ms = elapsed_ms
            await _emit_tool(tool_ev)
            await _emit_agent(AgentStep(
                name="YouTube & Transcript Agent", node="youtube_agent", source_kind="youtube",
                status="completed", summary=summary, sources_found=len(items),
                queries=queries, duration_ms=elapsed_ms, completed_at=_now_iso(),
            ))
            return {"raw_sources": items}
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            msg = f"YouTube Agent failed: {exc}"
            tool_ev.status = "failed"
            tool_ev.output_summary = str(exc)[:140]
            tool_ev.duration_ms = elapsed_ms
            await _emit_tool(tool_ev)
            await _emit_agent(AgentStep(
                name="YouTube & Transcript Agent", node="youtube_agent", source_kind="youtube",
                status="failed", error=str(exc)[:200], duration_ms=elapsed_ms, completed_at=_now_iso(),
            ))
            return {"raw_sources": [], "errors": [msg]}

    async def docs_web_node(state: GraphState) -> dict[str, Any]:
        want_docs = "docs" in source_set
        want_web = "web" in source_set
        if not want_docs and not want_web:
            await _emit_agent(AgentStep(name="Docs & Web Agent", node="docs_web_agent", source_kind="docs", status="skipped"))
            return {"raw_sources": []}

        started = time.perf_counter()
        queries = state["plan_queries"].get("docs" if want_docs else "web", [state["question"]])
        await _emit_agent(AgentStep(
            name="Docs & Web Agent", node="docs_web_agent", source_kind="docs" if want_docs else "web",
            status="running", queries=queries, started_at=_now_iso(),
        ))
        tool_ev = ToolEvent(
            id=f"tool_{uuid.uuid4().hex[:8]}",
            agent="Docs & Web Agent",
            tool="docs_web_search + html_extractor",
            input_summary=queries[0][:120],
            status="running",
            timestamp=_now_iso(),
        )
        await _emit_tool(tool_ev)

        try:
            items = await gather_docs_and_web(queries, want_docs=want_docs, want_web=want_web, depth=state["depth"])
            enriched = sum(1 for s in items if s.full_text_preview)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            summary = f"{len(items)} pages ({enriched} full-text extracted)"
            tool_ev.status = "completed"
            tool_ev.output_summary = summary
            tool_ev.duration_ms = elapsed_ms
            await _emit_tool(tool_ev)
            await _emit_agent(AgentStep(
                name="Docs & Web Agent", node="docs_web_agent", source_kind="docs" if want_docs else "web",
                status="completed", summary=summary, sources_found=len(items),
                queries=queries, duration_ms=elapsed_ms, completed_at=_now_iso(),
            ))
            return {"raw_sources": items}
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            msg = f"Docs & Web Agent failed: {exc}"
            tool_ev.status = "failed"
            tool_ev.output_summary = str(exc)[:140]
            tool_ev.duration_ms = elapsed_ms
            await _emit_tool(tool_ev)
            await _emit_agent(AgentStep(
                name="Docs & Web Agent", node="docs_web_agent", source_kind="docs",
                status="failed", error=str(exc)[:200], duration_ms=elapsed_ms, completed_at=_now_iso(),
            ))
            return {"raw_sources": [], "errors": [msg]}

    async def files_node(state: GraphState) -> dict[str, Any]:
        if "files" not in source_set:
            await _emit_agent(AgentStep(name="Document Reader Agent", node="files_agent", source_kind="files", status="skipped"))
            return {"raw_sources": []}

        started = time.perf_counter()
        await _emit_agent(AgentStep(
            name="Document Reader Agent", node="files_agent", source_kind="files",
            status="running", started_at=_now_iso(),
        ))
        tool_ev = ToolEvent(
            id=f"tool_{uuid.uuid4().hex[:8]}",
            agent="Document Reader Agent",
            tool="local_file_scanner",
            input_summary="Scanning uploaded PDFs/MD/TXT",
            status="running",
            timestamp=_now_iso(),
        )
        await _emit_tool(tool_ev)

        items = await gather_local_files(state["question"])
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        summary = f"{len(items)} matching file(s)"
        tool_ev.status = "completed"
        tool_ev.output_summary = summary
        tool_ev.duration_ms = elapsed_ms
        await _emit_tool(tool_ev)
        await _emit_agent(AgentStep(
            name="Document Reader Agent", node="files_agent", source_kind="files",
            status="completed", summary=summary, sources_found=len(items),
            duration_ms=elapsed_ms, completed_at=_now_iso(),
        ))
        return {"raw_sources": items}

    async def reviewer_node(state: GraphState) -> dict[str, Any]:
        started = time.perf_counter()
        await _emit_agent(AgentStep(name="Evidence Reviewer", node="reviewer", status="running", started_at=_now_iso()))

        deduped: list[EvidenceSource] = []
        seen_urls: set[str] = set()
        seen_titles: set[str] = set()
        for src in state.get("raw_sources", []):
            norm_url = src.url.split("#")[0].rstrip("/").lower()
            norm_title = re.sub(r"[^a-z0-9]", "", src.title.lower())[:75]
            if norm_url in seen_urls or (norm_title and norm_title in seen_titles):
                continue
            seen_urls.add(norm_url)
            if norm_title:
                seen_titles.add(norm_title)
            src.relevance_score = _score_source(state["question"], src)
            deduped.append(src)

        deduped.sort(key=lambda s: s.relevance_score, reverse=True)
        # Drop low-relevance noise unless we'd fall below 3 sources total
        filtered = [s for s in deduped if s.relevance_score >= 0.30]
        if len(filtered) >= 3:
            deduped = filtered
        capped = deduped[: (24 if state["depth"] == "thorough" else 14)]

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        await _emit_agent(AgentStep(
            name="Evidence Reviewer", node="reviewer", status="completed",
            summary=f"Ranked {len(capped)} unique sources from {len(state.get('raw_sources', []))} raw hits",
            sources_found=len(capped), duration_ms=elapsed_ms, completed_at=_now_iso(),
        ))
        return {"ranked_sources": capped}

    async def synthesizer_node(state: GraphState) -> dict[str, Any]:
        started = time.perf_counter()
        sources = state.get("ranked_sources", [])
        await _emit_agent(AgentStep(name="Brief Synthesizer", node="synthesizer", status="running", started_at=_now_iso()))

        if not sources:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            await _emit_agent(AgentStep(
                name="Brief Synthesizer", node="synthesizer", status="failed",
                error="No sources retrieved from the internet.", duration_ms=elapsed_ms, completed_at=_now_iso(),
            ))
            return {"brief": None, "errors": ["No sources could be retrieved. Try refining the question."]}

        llm = build_chat_model(temperature=0.2)
        tool_ev = ToolEvent(
            id=f"tool_{uuid.uuid4().hex[:8]}",
            agent="Brief Synthesizer",
            tool=f"synthesize ({llm.provider})",
            input_summary=f"Synthesizing {len(sources)} ranked sources",
            status="running",
            timestamp=_now_iso(),
        )
        await _emit_tool(tool_ev)

        brief: ResearchBrief | None = None
        if llm.client is not None:
            context_blocks: list[str] = []
            for idx, src in enumerate(sources[:16], start=1):
                body = (src.full_text_preview or src.excerpt)[:900]
                tag = src.kind.upper()
                if src.pdf_url:
                    tag += "/PDF"
                if src.transcript_available:
                    tag += "/TRANSCRIPT"
                context_blocks.append(f"[{idx}] ({tag} · {src.provider}) {src.title}\nURL: {src.url}\n{body}")
            context_text = "\n\n".join(context_blocks)

            try:
                sys_msg = SystemMessage(
                    content=(
                        "You are a principal research scientist synthesizing real evidence retrieved from the internet. "
                        "Use ONLY facts grounded in the numbered sources below. Cite sources with integer indices (1..N). "
                        "Respond with strict JSON ONLY matching this schema:\n"
                        "{\n"
                        '  "title": "concise brief title",\n'
                        '  "summary": "2-4 sentence executive summary referencing key sources",\n'
                        '  "summary_bullets": ["concise bullet point 1 citing [1]", "bullet point 2", "bullet point 3", "bullet point 4", "bullet point 5"],\n'
                        '  "findings": [{"claim": "...", "citations": [1, 2], "confidence": "high|medium|low"}],\n'
                        '  "takeaways": ["actionable takeaway 1", "..."],\n'
                        '  "gaps": ["evidence gap or limitation 1", "..."],\n'
                        '  "follow_up_questions": ["sharp follow-up question 1", "..."],\n'
                        '  "self_test": [{"question": "...", "answer": "...", "citations": [1]}]\n'
                        "}"
                    )
                )
                hum_msg = HumanMessage(
                    content=f"Research question: {state['question']}\n\nSources:\n{context_text}"
                )
                reply = await llm.client.ainvoke([sys_msg, hum_msg])
                parsed = _extract_json_block(str(reply.content))
                if parsed and parsed.get("summary"):
                    max_idx = len(sources)
                    def _valid_cites(raw: Any) -> list[int]:
                        if not isinstance(raw, list):
                            return []
                        return sorted({int(c) for c in raw if isinstance(c, (int, str)) and str(c).isdigit() and 1 <= int(c) <= max_idx})

                    findings = [
                        KeyFinding(
                            claim=str(f.get("claim", "")).strip(),
                            citations=_valid_cites(f.get("citations")),
                            confidence=f.get("confidence") if f.get("confidence") in ("high", "medium", "low") else "medium",
                        )
                        for f in (parsed.get("findings") or [])
                        if isinstance(f, dict) and str(f.get("claim", "")).strip()
                    ]
                    self_test = [
                        SelfTestItem(
                            question=str(item.get("question", "")).strip(),
                            answer=str(item.get("answer", "")).strip(),
                            citations=_valid_cites(item.get("citations")),
                        )
                        for item in (parsed.get("self_test") or [])
                        if isinstance(item, dict) and item.get("question") and item.get("answer")
                    ]
                    cited_all = {c for f in findings for c in f.citations}
                    raw_bullets = [
                        str(x).strip()
                        for x in (parsed.get("summary_bullets") or [])
                        if str(x).strip()
                    ][:6]
                    if not raw_bullets:
                        raw_bullets = [
                            f"{f.claim} {' '.join(f'[{c}]' for c in f.citations)}".strip()
                            for f in findings[:5]
                        ]
                    brief = ResearchBrief(
                        title=str(parsed.get("title") or state["question"])[:120],
                        summary=str(parsed["summary"]).strip(),
                        summary_bullets=raw_bullets,
                        findings=findings,
                        takeaways=[str(x).strip() for x in (parsed.get("takeaways") or []) if str(x).strip()][:6],
                        gaps=[str(x).strip() for x in (parsed.get("gaps") or []) if str(x).strip()][:5],
                        follow_up_questions=[str(x).strip() for x in (parsed.get("follow_up_questions") or []) if str(x).strip()][:4],
                        self_test=self_test[:4],
                        synthesis_engine=llm.provider,
                        synthesis_model=llm.model_name,
                        grounded_citation_count=len(cited_all),
                    )
                    brief.markdown = _format_brief_markdown(state["question"], brief, sources)
            except Exception:
                brief = None

        if brief is None:
            brief = _extractive_brief(state["question"], sources)

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        tool_ev.status = "completed"
        tool_ev.output_summary = f"Brief ready ({brief.synthesis_engine}, {brief.grounded_citation_count} citations)"
        tool_ev.duration_ms = elapsed_ms
        await _emit_tool(tool_ev)
        await _emit_agent(AgentStep(
            name="Brief Synthesizer", node="synthesizer", status="completed",
            summary=tool_ev.output_summary, sources_found=brief.grounded_citation_count,
            duration_ms=elapsed_ms, completed_at=_now_iso(),
        ))
        return {"brief": brief}

    builder = StateGraph(GraphState)
    builder.add_node("planner", planner_node)
    builder.add_node("papers_agent", papers_node)
    builder.add_node("youtube_agent", youtube_node)
    builder.add_node("docs_web_agent", docs_web_node)
    builder.add_node("files_agent", files_node)
    builder.add_node("reviewer", reviewer_node)
    builder.add_node("synthesizer", synthesizer_node)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "papers_agent")
    builder.add_edge("planner", "youtube_agent")
    builder.add_edge("planner", "docs_web_agent")
    builder.add_edge("planner", "files_agent")
    builder.add_edge("papers_agent", "reviewer")
    builder.add_edge("youtube_agent", "reviewer")
    builder.add_edge("docs_web_agent", "reviewer")
    builder.add_edge("files_agent", "reviewer")
    builder.add_edge("reviewer", "synthesizer")
    builder.add_edge("synthesizer", END)

    graph = builder.compile()
    final_state = await graph.ainvoke(
        {
            "question": question,
            "requested_sources": list(requested_sources),
            "depth": depth,
            "plan_queries": {},
            "raw_sources": [],
            "ranked_sources": [],
            "brief": None,
            "errors": [],
        }
    )
    return dict(final_state)
