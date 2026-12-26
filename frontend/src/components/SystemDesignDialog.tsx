import { Cpu, Layers, Server, Sparkles, Workflow, X } from 'lucide-react';
import { Badge } from '@/components/ui/badge-clean';
import { Button } from '@/components/ui/button-clean';
import { Separator } from '@/components/ui/separator-clean';

const STACK = [
  {
    group: 'AI & Orchestration',
    icon: Workflow,
    items: ['LangGraph (StateGraph)', 'LangChain Core', 'OpenRouter / OpenAI / Anthropic / Gemini / Ollama', 'Extractive citation-locked fallback'],
  },
  {
    group: 'Real-Time Retrieval Tools',
    icon: Layers,
    items: ['arXiv, OpenAlex, Crossref, Semantic Scholar', 'pypdf (open-access PDF extraction)', 'youtube-transcript-api (timestamped)', 'DuckDuckGo, Wikipedia, Tavily / SearXNG, BS4'],
  },
  {
    group: 'Backend & Persistence',
    icon: Server,
    items: ['Python 3.12 + FastAPI', 'Uvicorn ASGI + Server-Sent Events (SSE)', 'SQLite (WAL mode) run archive', 'File upload scanner (.pdf, .md, .txt)'],
  },
  {
    group: 'Frontend & Hosting',
    icon: Cpu,
    items: ['React 19 + TypeScript + Vite', 'affectUI (Clean, free registry)', 'Render Blueprint (Web Service + Static Site)', 'GitHub Actions CI (pytest + tsc + build)'],
  },
];

const PIPELINE_STEPS = [
  {
    step: '01',
    title: 'Query Planner (LangChain)',
    detail: 'Decomposes your research question into tailored sub-queries for scholarly papers, YouTube videos, official docs, and open web.',
  },
  {
    step: '02',
    title: 'Parallel Fan-Out (LangGraph)',
    detail: 'Paper & PDF Agent, YouTube & Transcript Agent, Docs & Web Agent, and Document Reader Agent execute concurrently.',
  },
  {
    step: '03',
    title: 'Evidence Reviewer',
    detail: 'Deduplicates URLs/titles and scores every source by relevance, reliability tier, citation count, and extracted PDF/transcript depth.',
  },
  {
    step: '04',
    title: 'AI Brief Synthesizer + SSE Stream',
    detail: 'Generates an AI summary with bullet points, inline [N] citations, key findings, gaps, and self-test Q&A streamed live via SSE.',
  },
];

export function SystemDesignDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  if (!open) return null;

  return (
    <div className="fn-modal-backdrop" onClick={onClose}>
      <div
        className="fn-modal fn-modal-wide"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Fieldnote System Design"
      >
        <div className="fn-row" style={{ justifyContent: 'space-between', marginBottom: 14 }}>
          <div>
            <div className="fn-row" style={{ gap: 8, marginBottom: 3 }}>
              <span style={{ fontSize: 16, fontWeight: 650 }}>Fieldnote System Design</span>
              <Badge tone="info" icon={<Sparkles size={11} />}>
                v2.0 Architecture
              </Badge>
            </div>
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
              End-to-end LangChain + LangGraph multi-agent research architecture deployed on Render.
            </div>
          </div>
          <Button variant="ghost" size="sm" icon={<X size={15} />} onClick={onClose} aria-label="Close" />
        </div>

        {/* Block Diagram SVG */}
        <div className="fn-diagram-box">
          <svg
            viewBox="0 0 820 265"
            width="100%"
            role="img"
            aria-label="Fieldnote multi-agent architecture block diagram"
            style={{ display: 'block' }}
          >
            <defs>
              <marker id="fn-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--text-muted)" />
              </marker>
            </defs>

            {/* User / React Frontend */}
            <rect x="12" y="96" width="122" height="72" rx="10" fill="var(--surface)" stroke="#ed5939" strokeWidth="1.6" />
            <text x="73" y="124" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="var(--text)">React 19 UI</text>
            <text x="73" y="140" textAnchor="middle" fontSize="9.5" fill="var(--text-muted)">affectUI (Clean)</text>
            <text x="73" y="153" textAnchor="middle" fontSize="9" fill="#ed5939">Render Static Site</text>

            {/* FastAPI + SSE */}
            <line x1="134" y1="132" x2="170" y2="132" stroke="var(--text-muted)" strokeWidth="1.4" markerEnd="url(#fn-arrow)" />
            <rect x="172" y="96" width="114" height="72" rx="10" fill="var(--surface)" stroke="var(--border-strong)" strokeWidth="1.2" />
            <text x="229" y="124" textAnchor="middle" fontSize="11.5" fontWeight="700" fill="var(--text)">FastAPI</text>
            <text x="229" y="140" textAnchor="middle" fontSize="9.5" fill="var(--text-muted)">REST + SSE Stream</text>
            <text x="229" y="153" textAnchor="middle" fontSize="9" fill="var(--text-muted)">Render Web Service</text>

            {/* Planner */}
            <line x1="286" y1="132" x2="316" y2="132" stroke="var(--text-muted)" strokeWidth="1.4" markerEnd="url(#fn-arrow)" />
            <rect x="318" y="98" width="96" height="68" rx="10" fill="var(--brand-soft)" stroke="#ed5939" strokeWidth="1.2" />
            <text x="366" y="127" textAnchor="middle" fontSize="11" fontWeight="700" fill="var(--text)">Planner</text>
            <text x="366" y="142" textAnchor="middle" fontSize="9" fill="var(--text-muted)">LangChain LLM</text>

            {/* Fan-out lines to 4 specialist agents */}
            <path d="M 414 132 L 434 132 L 434 38 L 452 38" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" markerEnd="url(#fn-arrow)" />
            <path d="M 414 132 L 434 132 L 434 100 L 452 100" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" markerEnd="url(#fn-arrow)" />
            <path d="M 414 132 L 434 132 L 434 162 L 452 162" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" markerEnd="url(#fn-arrow)" />
            <path d="M 414 132 L 434 132 L 434 224 L 452 224" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" markerEnd="url(#fn-arrow)" />

            {/* Agent 1: Papers */}
            <rect x="454" y="14" width="136" height="48" rx="8" fill="var(--surface)" stroke="var(--border-strong)" strokeWidth="1.1" />
            <text x="522" y="34" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--text)">Paper &amp; PDF Agent</text>
            <text x="522" y="49" textAnchor="middle" fontSize="8.5" fill="var(--text-muted)">arXiv · OpenAlex · pypdf</text>

            {/* Agent 2: YouTube */}
            <rect x="454" y="76" width="136" height="48" rx="8" fill="var(--surface)" stroke="var(--border-strong)" strokeWidth="1.1" />
            <text x="522" y="96" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--text)">YouTube Agent</text>
            <text x="522" y="111" textAnchor="middle" fontSize="8.5" fill="var(--text-muted)">Search + Transcript API</text>

            {/* Agent 3: Docs/Web */}
            <rect x="454" y="138" width="136" height="48" rx="8" fill="var(--surface)" stroke="var(--border-strong)" strokeWidth="1.1" />
            <text x="522" y="158" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--text)">Docs &amp; Web Agent</text>
            <text x="522" y="173" textAnchor="middle" fontSize="8.5" fill="var(--text-muted)">Tavily / DDG · Wiki · BS4</text>

            {/* Agent 4: Local Files */}
            <rect x="454" y="200" width="136" height="48" rx="8" fill="var(--surface)" stroke="var(--border-strong)" strokeWidth="1.1" />
            <text x="522" y="220" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--text)">File Reader Agent</text>
            <text x="522" y="235" textAnchor="middle" fontSize="8.5" fill="var(--text-muted)">Uploaded PDF / MD / TXT</text>

            {/* Fan-in lines to Reviewer */}
            <path d="M 590 38 L 608 38 L 608 132 L 622 132" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" markerEnd="url(#fn-arrow)" />
            <path d="M 590 100 L 608 100 L 608 132 L 622 132" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" />
            <path d="M 590 162 L 608 162 L 608 132 L 622 132" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" />
            <path d="M 590 224 L 608 224 L 608 132 L 622 132" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" />

            {/* Reviewer + Synthesizer */}
            <rect x="624" y="64" width="100" height="58" rx="9" fill="var(--surface)" stroke="var(--border-strong)" strokeWidth="1.2" />
            <text x="674" y="89" textAnchor="middle" fontSize="10.5" fontWeight="700" fill="var(--text)">Reviewer</text>
            <text x="674" y="104" textAnchor="middle" fontSize="8.5" fill="var(--text-muted)">Dedupe &amp; Rank</text>

            <line x1="674" y1="122" x2="674" y2="142" stroke="var(--text-muted)" strokeWidth="1.3" markerEnd="url(#fn-arrow)" />

            <rect x="624" y="144" width="100" height="60" rx="9" fill="#ed5939" />
            <text x="674" y="170" textAnchor="middle" fontSize="10.5" fontWeight="700" fill="#f5f1e8">Synthesizer</text>
            <text x="674" y="185" textAnchor="middle" fontSize="8.5" fill="#f5f1e8">Summary + [N]</text>

            {/* SQLite Store */}
            <line x1="724" y1="174" x2="742" y2="174" stroke="var(--text-muted)" strokeWidth="1.2" markerEnd="url(#fn-arrow)" />
            <rect x="744" y="138" width="64" height="72" rx="9" fill="var(--surface)" stroke="var(--border-strong)" strokeWidth="1.2" />
            <text x="776" y="169" textAnchor="middle" fontSize="10.5" fontWeight="700" fill="var(--text)">SQLite</text>
            <text x="776" y="184" textAnchor="middle" fontSize="8.5" fill="var(--text-muted)">WAL DB</text>
          </svg>
        </div>

        {/* How It Works */}
        <div style={{ marginTop: 16 }}>
          <div className="fn-field-label" style={{ marginBottom: 8 }}>How It Works</div>
          <div className="fn-design-steps">
            {PIPELINE_STEPS.map((s) => (
              <div key={s.step} className="fn-design-step">
                <span className="fn-design-step-num">{s.step}</span>
                <div>
                  <div style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text)' }}>{s.title}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.45 }}>{s.detail}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div style={{ margin: '14px 0' }}>
          <Separator />
        </div>

        {/* Tech Stack */}
        <div>
          <div className="fn-field-label" style={{ marginBottom: 8 }}>Tech Stack</div>
          <div className="fn-design-stack">
            {STACK.map((section) => {
              const Icon = section.icon;
              return (
                <div key={section.group} className="fn-design-stack-card">
                  <div className="fn-row" style={{ gap: 6, marginBottom: 6 }}>
                    <Icon size={13} color="#ed5939" />
                    <span style={{ fontSize: 12, fontWeight: 650, color: 'var(--text)' }}>{section.group}</span>
                  </div>
                  <ul>
                    {section.items.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        </div>

        <div className="fn-row" style={{ justifyContent: 'flex-end', marginTop: 16 }}>
          <Button variant="primary" size="sm" onClick={onClose}>
            Done
          </Button>
        </div>
      </div>
    </div>
  );
}
