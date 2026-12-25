"""Offline deterministic tests for Fieldnote's LangGraph pipeline and FastAPI routes."""

from __future__ import annotations

import pytest
from app.graph import _heuristic_plan, _score_source, _extractive_brief
from app.models import EvidenceSource
from app.store import RunStore
from app.models import ResearchRun


def test_heuristic_plan_produces_queries_for_all_sources() -> None:
    plan = _heuristic_plan("How does Retrieval Augmented Generation reduce hallucinations?")
    assert set(plan.keys()) == {"papers", "youtube", "docs", "web"}
    assert all(len(v) >= 1 for v in plan.values())


def test_score_source_prefers_scholarly_and_extracted_pdf() -> None:
    scholarly = EvidenceSource(
        id="p1",
        kind="papers",
        title="Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
        url="https://arxiv.org/abs/2005.11401",
        pdf_url="https://arxiv.org/pdf/2005.11401.pdf",
        provider="arXiv",
        reliability="scholarly",
        excerpt="Retrieval augmented generation reduces hallucinations by grounding outputs.",
        pdf_extracted=True,
        citation_count=4000,
        agent="Paper & PDF Agent",
    )
    web = EvidenceSource(
        id="w1",
        kind="web",
        title="Random Blog Post",
        url="https://example.com/blog",
        provider="DuckDuckGo",
        reliability="web_context",
        excerpt="A short overview of AI models.",
        agent="Docs & Web Agent",
    )
    q = "retrieval augmented generation hallucinations"
    assert _score_source(q, scholarly) > _score_source(q, web)


def test_extractive_brief_is_grounded_in_real_sources() -> None:
    sources = [
        EvidenceSource(
            id="p1",
            kind="papers",
            title="Attention Is All You Need",
            url="https://arxiv.org/abs/1706.03762",
            pdf_url="https://arxiv.org/pdf/1706.03762.pdf",
            provider="arXiv",
            reliability="scholarly",
            excerpt=(
                "The dominant sequence transduction models are based on complex recurrent or convolutional "
                "neural networks. We propose the Transformer, a model architecture dispensing with recurrence "
                "and relying entirely on an attention mechanism to draw global dependencies."
            ),
            pdf_extracted=True,
            agent="Paper & PDF Agent",
        )
    ]
    brief = _extractive_brief("transformer attention architecture", sources)
    assert brief.synthesis_engine == "extractive"
    assert len(brief.findings) >= 1
    assert "[1]" in brief.markdown


def test_sqlite_store_roundtrip(tmp_path) -> None:
    store = RunStore(tmp_path / "test.db", max_runs=10)
    run = ResearchRun(
        id="run-123",
        question="What is LangGraph?",
        requested_sources=["papers", "docs"],
        depth="quick",
        status="completed",
        created_at="2026-12-25T10:00:00Z",
        completed_at="2026-12-25T10:00:05Z",
    )
    store.save(run)
    loaded = store.get("run-123")
    assert loaded is not None
    assert loaded.question == "What is LangGraph?"
    assert len(store.list_summaries()) == 1
    assert store.delete("run-123") is True
    assert store.get("run-123") is None
