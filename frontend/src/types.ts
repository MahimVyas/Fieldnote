export type SourceKind = 'papers' | 'youtube' | 'docs' | 'web' | 'files';
export type DepthKind = 'quick' | 'thorough';
export type RunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
export type ReliabilityTier =
  | 'scholarly'
  | 'official_docs'
  | 'primary_file'
  | 'video_transcript'
  | 'web_context';

export interface TranscriptSnippet {
  start: number;
  duration: number;
  text: string;
}

export interface EvidenceSource {
  id: string;
  kind: SourceKind;
  title: string;
  url: string;
  pdf_url?: string | null;
  video_id?: string | null;
  thumbnail_url?: string | null;
  channel?: string | null;
  duration?: string | null;
  authors: string[];
  year?: number | null;
  venue?: string | null;
  doi?: string | null;
  citation_count?: number | null;
  provider: string;
  reliability: ReliabilityTier;
  excerpt: string;
  full_text_preview?: string | null;
  transcript_available: boolean;
  transcript_snippets: TranscriptSnippet[];
  pdf_extracted: boolean;
  relevance_score: number;
  agent: string;
}

export interface KeyFinding {
  claim: string;
  citations: number[];
  confidence: 'high' | 'medium' | 'low';
}

export interface SelfTestItem {
  question: string;
  answer: string;
  citations: number[];
}

export interface ResearchBrief {
  title: string;
  summary: string;
  summary_bullets?: string[];
  findings: KeyFinding[];
  takeaways: string[];
  gaps: string[];
  follow_up_questions: string[];
  self_test: SelfTestItem[];
  synthesis_engine: string;
  synthesis_model?: string | null;
  grounded_citation_count: number;
  markdown: string;
}

export interface AgentStep {
  name: string;
  node: string;
  source_kind?: string | null;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'skipped';
  summary?: string | null;
  sources_found: number;
  queries: string[];
  duration_ms?: number | null;
  error?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface ToolEvent {
  id: string;
  agent: string;
  tool: string;
  input_summary: string;
  output_summary?: string | null;
  status: 'running' | 'completed' | 'failed';
  duration_ms?: number | null;
  timestamp: string;
}

export interface ResearchRun {
  id: string;
  question: string;
  requested_sources: SourceKind[];
  depth: DepthKind;
  status: RunStatus;
  plan_queries: Record<string, string[]>;
  agents: AgentStep[];
  tool_events: ToolEvent[];
  sources: EvidenceSource[];
  brief?: ResearchBrief | null;
  errors: string[];
  created_at: string;
  completed_at?: string | null;
}

export interface ResearchRunSummary {
  id: string;
  question: string;
  status: RunStatus;
  depth: DepthKind;
  requested_sources: SourceKind[];
  source_count: number;
  pdf_count: number;
  youtube_count: number;
  synthesis_engine?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface DocumentItem {
  filename: string;
  size_bytes: number;
  extension: string;
  modified_at: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  uptime_seconds: number;
  llm_provider: string;
  llm_model?: string | null;
  search_provider: string;
  active_runs: number;
  saved_runs: number;
  documents_count: number;
}
