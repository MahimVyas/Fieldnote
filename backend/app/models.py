"""Pydantic schemas shared across the API, LangGraph state, and SQLite store."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

SourceKind = Literal["papers", "youtube", "docs", "web", "files"]
DepthKind = Literal["quick", "thorough"]
RunStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
ReliabilityTier = Literal["scholarly", "official_docs", "primary_file", "video_transcript", "web_context"]


class ResearchRequest(BaseModel):
    question: str = Field(..., min_length=4, max_length=1000)
    sources: list[SourceKind] = Field(default_factory=lambda: ["papers", "youtube", "docs", "web"])
    depth: DepthKind = "thorough"


class TranscriptSnippet(BaseModel):
    start: float
    duration: float = 0.0
    text: str


class EvidenceSource(BaseModel):
    id: str
    kind: SourceKind
    title: str
    url: str
    pdf_url: str | None = None
    video_id: str | None = None
    thumbnail_url: str | None = None
    channel: str | None = None
    duration: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    citation_count: int | None = None
    provider: str
    reliability: ReliabilityTier
    excerpt: str
    full_text_preview: str | None = None
    transcript_available: bool = False
    transcript_snippets: list[TranscriptSnippet] = Field(default_factory=list)
    pdf_extracted: bool = False
    relevance_score: float = 0.0
    agent: str


class KeyFinding(BaseModel):
    claim: str
    citations: list[int] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "medium"


class SelfTestItem(BaseModel):
    question: str
    answer: str
    citations: list[int] = Field(default_factory=list)


class ResearchBrief(BaseModel):
    title: str
    summary: str
    summary_bullets: list[str] = Field(default_factory=list)
    findings: list[KeyFinding] = Field(default_factory=list)
    takeaways: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    self_test: list[SelfTestItem] = Field(default_factory=list)
    synthesis_engine: str
    synthesis_model: str | None = None
    grounded_citation_count: int = 0
    markdown: str = ""


class AgentStep(BaseModel):
    name: str
    node: str
    source_kind: str | None = None
    status: Literal["queued", "running", "completed", "failed", "skipped"] = "queued"
    summary: str | None = None
    sources_found: int = 0
    queries: list[str] = Field(default_factory=list)
    duration_ms: int | None = None
    error: str | None = None
    started_at: str | None = None
    completed_at: str | None = None


class ToolEvent(BaseModel):
    id: str
    agent: str
    tool: str
    input_summary: str
    output_summary: str | None = None
    status: Literal["running", "completed", "failed"] = "running"
    duration_ms: int | None = None
    timestamp: str


class ResearchRun(BaseModel):
    id: str
    question: str
    requested_sources: list[SourceKind]
    depth: DepthKind
    status: RunStatus
    plan_queries: dict[str, list[str]] = Field(default_factory=dict)
    agents: list[AgentStep] = Field(default_factory=list)
    tool_events: list[ToolEvent] = Field(default_factory=list)
    sources: list[EvidenceSource] = Field(default_factory=list)
    brief: ResearchBrief | None = None
    errors: list[str] = Field(default_factory=list)
    created_at: str
    completed_at: str | None = None


class ResearchRunSummary(BaseModel):
    id: str
    question: str
    status: RunStatus
    depth: DepthKind
    requested_sources: list[SourceKind]
    source_count: int
    pdf_count: int
    youtube_count: int
    synthesis_engine: str | None = None
    created_at: str
    completed_at: str | None = None


class DocumentItem(BaseModel):
    filename: str
    size_bytes: int
    extension: str
    modified_at: str


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    uptime_seconds: int
    llm_provider: str
    llm_model: str | None = None
    search_provider: str
    active_runs: int
    saved_runs: int
    documents_count: int
