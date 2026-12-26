import { useCallback, useEffect, useRef, useState, type MouseEvent } from 'react';
import {
  ArrowRight,
  BookOpen,
  Compass,
  ExternalLink,
  FileText,
  FolderOpen,
  Globe,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  PlaySquare,
  Plus,
  Settings,
  Sun,
  Trash2,
  Workflow,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge-clean';
import { Button } from '@/components/ui/button-clean';
import { EmptyState } from '@/components/ui/empty-state-clean';
import { Kbd } from '@/components/ui/kbd-clean';
import { NumberTicker } from '@/components/ui/number-ticker';
import { SegmentedControl } from '@/components/ui/segmented-control-clean';
import { AgentTrace } from '@/components/AgentTrace';
import { BriefView } from '@/components/BriefView';
import { ResearchAnimation } from '@/components/ResearchAnimation';
import { SettingsDialog } from '@/components/SettingsDialog';
import { SourcesView } from '@/components/SourcesView';
import { SystemDesignDialog } from '@/components/SystemDesignDialog';
import { useToast } from '@/components/Toast';
import { api, subscribeToRun } from '@/api';
import type {
  DepthKind,
  HealthResponse,
  ResearchRun,
  ResearchRunSummary,
  SourceKind,
} from '@/types';

const SOURCE_OPTIONS: { id: SourceKind; label: string; icon: typeof FileText }[] = [
  { id: 'papers', label: 'Papers & PDFs', icon: FileText },
  { id: 'youtube', label: 'YouTube', icon: PlaySquare },
  { id: 'docs', label: 'Docs', icon: BookOpen },
  { id: 'web', label: 'Web', icon: Globe },
  { id: 'files', label: 'My Files', icon: FolderOpen },
];

const SUGGESTIONS = [
  {
    label: 'ML Research + PDFs',
    text: 'How do FlashAttention-2 and ring attention reduce memory bottlenecks for long-context LLMs?',
  },
  {
    label: 'Agent Architecture',
    text: 'Compare LangGraph state machines vs CrewAI for production multi-agent research workflows',
  },
  {
    label: 'Systems Engineering',
    text: 'Best practices for deploying FastAPI SSE streaming backends on Render with low latency',
  },
  {
    label: 'RAG Evaluation',
    text: 'Methods and benchmarks for measuring faithfulness and hallucinations in RAG systems',
  },
];

type ActiveTab = 'brief' | 'sources' | 'trace';

export default function App() {
  const [question, setQuestion] = useState('');
  const [sources, setSources] = useState<SourceKind[]>(['papers', 'youtube', 'docs', 'web']);
  const [depth, setDepth] = useState<DepthKind>('thorough');
  const [runs, setRuns] = useState<ResearchRunSummary[]>([]);
  const [activeRun, setActiveRun] = useState<ResearchRun | null>(null);
  const [tab, setTab] = useState<ActiveTab>('brief');
  const [highlightedSource, setHighlightedSource] = useState<number | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [designOpen, setDesignOpen] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth > 900 : true
  );
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    if (typeof window === 'undefined') return 'light';
    const saved = window.localStorage.getItem('fieldnote_theme');
    if (saved === 'dark' || saved === 'light') return saved;
    return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });
  const unsubRef = useRef<(() => void) | null>(null);
  const toast = useToast();

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    window.localStorage.setItem('fieldnote_theme', theme);
  }, [theme]);

  const toggleTheme = (e: MouseEvent<HTMLButtonElement>) => {
    const next = theme === 'dark' ? 'light' : 'dark';
    const x = `${Math.round((e.clientX / window.innerWidth) * 100)}%`;
    const y = `${Math.round((e.clientY / window.innerHeight) * 100)}%`;
    document.documentElement.style.setProperty('--fn-tx', x);
    document.documentElement.style.setProperty('--fn-ty', y);

    const doc = document as Document & {
      startViewTransition?: (cb: () => void) => void;
    };
    if (doc.startViewTransition && !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      doc.startViewTransition(() => {
        document.documentElement.setAttribute('data-theme', next);
        setTheme(next);
      });
    } else {
      setTheme(next);
    }
  };

  const refreshMeta = useCallback(async () => {
    try {
      const [h, list] = await Promise.all([api.health(), api.listRuns()]);
      setHealth(h);
      setHealthError(false);
      setRuns(list);
    } catch {
      setHealth(null);
      setHealthError(true);
    }
  }, []);

  useEffect(() => {
    void refreshMeta();
    return () => {
      unsubRef.current?.();
    };
  }, [refreshMeta]);

  const toggleSource = (id: SourceKind) => {
    setSources((prev) => {
      if (prev.includes(id)) {
        if (prev.length === 1) return prev;
        return prev.filter((s) => s !== id);
      }
      return [...prev, id];
    });
  };

  const openRun = async (id: string) => {
    setError(null);
    if (window.innerWidth <= 900) setSidebarOpen(false);
    unsubRef.current?.();
    try {
      const full = await api.getRun(id);
      setActiveRun(full);
      setTab(full.brief ? 'brief' : 'trace');
      if (full.status === 'running' || full.status === 'queued') {
        attachStream(full.id);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load run.';
      setError(msg);
      toast.error('Could not load run', msg);
    }
  };

  const attachStream = (runId: string) => {
    unsubRef.current?.();
    unsubRef.current = subscribeToRun(runId, {
      onAgent: (step) => {
        setActiveRun((prev) => {
          if (!prev || prev.id !== runId) return prev;
          const idx = prev.agents.findIndex((a) => a.node === step.node);
          const nextAgents = [...prev.agents];
          if (idx === -1) nextAgents.push(step);
          else nextAgents[idx] = step;
          return { ...prev, status: 'running', agents: nextAgents };
        });
      },
      onTool: (ev) => {
        setActiveRun((prev) => {
          if (!prev || prev.id !== runId) return prev;
          const idx = prev.tool_events.findIndex((t) => t.id === ev.id);
          const nextTools = [...prev.tool_events];
          if (idx === -1) nextTools.push(ev);
          else nextTools[idx] = ev;
          return { ...prev, tool_events: nextTools };
        });
      },
      onComplete: (completed) => {
        setActiveRun(completed);
        setTab(completed.brief ? 'brief' : 'trace');
        void refreshMeta();
        if (completed.status === 'completed') {
          const pdfs = completed.sources.filter((s) => s.pdf_url).length;
          toast.success(
            'Research complete',
            `Gathered ${completed.sources.length} sources${pdfs ? ` (${pdfs} PDFs)` : ''} and generated AI summary.`
          );
        } else {
          toast.error('Research failed', completed.errors[0] || 'Check Agent Trace for details.');
        }
      },
      onError: (err) => {
        setError(err.message);
        toast.error('Live stream error', err.message);
      },
    });
  };

  const startResearch = async (overrideQuestion?: string) => {
    const q = (overrideQuestion ?? question).trim();
    if (q.length < 4) {
      const msg = 'Enter a specific research question (at least 4 characters).';
      setError(msg);
      toast.warning('Question too short', msg);
      return;
    }
    setError(null);
    setSubmitting(true);
    setHighlightedSource(null);
    try {
      const created = await api.createRun({ question: q, sources, depth });
      setActiveRun(created);
      setQuestion('');
      setTab('trace');
      toast.info('Research started', `Dispatching ${sources.length} agent stream(s)…`);
      attachStream(created.id);
      void refreshMeta();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not start research run.';
      setError(msg);
      toast.error('Failed to start run', msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteRun = async (id: string) => {
    try {
      await api.deleteRun(id);
      setRuns((prev) => prev.filter((r) => r.id !== id));
      if (activeRun?.id === id) {
        setActiveRun(null);
      }
      toast.info('Run deleted', 'Removed from your research history.');
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to delete run.';
      setError(msg);
      toast.error('Delete failed', msg);
    }
  };

  const handleJumpToSource = (idx: number) => {
    setHighlightedSource(idx);
    setTab('sources');
    setTimeout(() => {
      document.getElementById(`source-${idx}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 80);
  };

  const pdfCount = activeRun?.sources.filter((s) => s.pdf_url).length ?? 0;
  const ytCount = activeRun?.sources.filter((s) => s.kind === 'youtube').length ?? 0;
  const txCount = activeRun?.sources.filter((s) => s.transcript_available).length ?? 0;
  const isRunning = activeRun?.status === 'running' || activeRun?.status === 'queued';

  return (
    <div className="fn-shell" data-sidebar-open={sidebarOpen ? 'true' : 'false'}>
      {sidebarOpen && (
        <div
          className="fn-sidebar-backdrop"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}
      {/* Sidebar */}
      <aside className="fn-sidebar" aria-hidden={!sidebarOpen}>
        <div className="fn-brand">
          <div className="fn-brand-left">
            <div className="fn-logo">
              <Compass size={15} />
            </div>
            <div>
              <div className="fn-brand-name">Fieldnote</div>
              <div className="fn-brand-tag">LangGraph Research</div>
            </div>
          </div>
          <div className="fn-row" style={{ gap: 4 }}>
            <Button
              variant="secondary"
              size="sm"
              icon={<Plus size={13} />}
              onClick={() => {
                unsubRef.current?.();
                setActiveRun(null);
                setError(null);
                if (window.innerWidth <= 900) setSidebarOpen(false);
              }}
              aria-label="New research"
              title="New research"
            />
            <Button
              variant="ghost"
              size="sm"
              icon={<PanelLeftClose size={14} />}
              onClick={() => setSidebarOpen(false)}
              aria-label="Close sidebar"
              title="Close sidebar"
            />
          </div>
        </div>

        <div className="fn-sidebar-scroll">
          <div className="fn-sidebar-label">
            <span>History</span>
            <span>{runs.length}</span>
          </div>
          {runs.length === 0 ? (
            <div style={{ padding: '12px 8px', fontSize: 12, color: '#71717a' }}>
              Your saved research briefs will appear here.
            </div>
          ) : (
            <div className="fn-stack" style={{ gap: 2 }}>
              {runs.map((item) => (
                <div
                  key={item.id}
                  className="fn-run-item"
                  data-active={activeRun?.id === item.id ? 'true' : 'false'}
                  onClick={() => void openRun(item.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void openRun(item.id);
                  }}
                >
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="fn-run-title">{item.question}</div>
                    <div className="fn-run-meta">
                      <span>{item.source_count} sources</span>
                      {item.pdf_count > 0 && <span>· {item.pdf_count} PDFs</span>}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      void handleDeleteRun(item.id);
                    }}
                    style={{
                      background: 'none',
                      border: 'none',
                      color: '#a1a1aa',
                      cursor: 'pointer',
                      padding: 2,
                      display: 'inline-flex',
                    }}
                    aria-label="Delete run"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="fn-sidebar-footer">
          <div className="fn-health-row">
            <Badge
              tone={health ? 'success' : healthError ? 'danger' : 'neutral'}
              dot
              live={Boolean(health && isRunning)}
            >
              {health ? `${health.llm_provider} · online` : healthError ? 'Backend offline' : 'Connecting…'}
            </Badge>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10.5 }}>
              {health ? `v${health.version}` : ''}
            </span>
          </div>
          <Button
            variant="secondary"
            size="sm"
            icon={<Settings size={13} />}
            onClick={() => setSettingsOpen(true)}
            style={{ width: '100%', justifyContent: 'center' }}
          >
            Backend & Files
          </Button>
          <Button
            variant="secondary"
            size="sm"
            icon={<Workflow size={13} />}
            onClick={() => setDesignOpen(true)}
            style={{ width: '100%', justifyContent: 'center' }}
          >
            System Design
          </Button>
          <div className="fn-project-links">
            <a
              href="https://odm-llm.vercel.app/chat"
              target="_blank"
              rel="noreferrer"
              className="fn-project-link"
            >
              ODM <ExternalLink size={10} />
            </a>
            <a
              href="https://mahimvyas.github.io/AutoTriage-ITSM/"
              target="_blank"
              rel="noreferrer"
              className="fn-project-link"
            >
              AutoTriage <ExternalLink size={10} />
            </a>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="fn-main">
        <header className="fn-topbar">
          <div className="fn-topbar-left">
            <Button
              variant="ghost"
              size="sm"
              className="fn-sidebar-toggle"
              icon={sidebarOpen ? <PanelLeftClose size={15} /> : <PanelLeftOpen size={15} />}
              onClick={() => setSidebarOpen((o) => !o)}
              aria-label={sidebarOpen ? 'Close sidebar' : 'Open sidebar'}
              title={sidebarOpen ? 'Close sidebar' : 'Open sidebar'}
            />
            <span className="fn-topbar-title">
              {activeRun ? activeRun.question : 'New Research Session'}
            </span>
          </div>
          <div className="fn-topbar-actions">
            {activeRun && (
              <Button
                variant="secondary"
                size="sm"
                icon={<Plus size={13} />}
                onClick={() => {
                  unsubRef.current?.();
                  setActiveRun(null);
                  setError(null);
                }}
              >
                New
              </Button>
            )}
            <Button
              variant="ghost"
              size="sm"
              icon={
                <span key={theme} className="fn-theme-toggle-icon">
                  {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
                </span>
              }
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
              title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
            />
            <Button
              variant="ghost"
              size="sm"
              icon={<Settings size={14} />}
              onClick={() => setSettingsOpen(true)}
              aria-label="Settings"
            />
          </div>
        </header>

        <div className="fn-content">
          {error && <div className="fn-error-banner">{error}</div>}

          {!activeRun ? (
            <section className="fn-hero">
              <div className="fn-hero-eyebrow">
                <Badge tone="neutral">LangChain + LangGraph</Badge>
                <Badge tone="info">Real PDFs · YouTube Transcripts · Docs</Badge>
              </div>
              <h1 className="fn-hero-title">Research the real web, traced to every source.</h1>
              <p className="fn-hero-sub">
                Dispatch parallel specialist agents across arXiv, OpenAlex, Crossref, YouTube transcripts,
                official documentation, and your uploaded files. Receive a citation-grounded evidence brief
                with direct PDFs and timestamps.
              </p>

              <div className="fn-composer">
                <textarea
                  className="fn-composer-input"
                  placeholder="Ask a technical, scientific, or engineering research question…"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  onKeyDown={(e) => {
                    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                      e.preventDefault();
                      void startResearch();
                    }
                  }}
                />
                <div className="fn-composer-bar">
                  <div className="fn-source-pills">
                    {SOURCE_OPTIONS.map((opt) => {
                      const Icon = opt.icon;
                      const active = sources.includes(opt.id);
                      return (
                        <button
                          key={opt.id}
                          type="button"
                          className="fn-source-pill"
                          data-active={active ? 'true' : 'false'}
                          onClick={() => toggleSource(opt.id)}
                        >
                          <Icon size={12} />
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>
                  <div className="fn-composer-right">
                    <SegmentedControl
                      variant="tray"
                      size="sm"
                      value={depth}
                      onChange={(v) => setDepth(v as DepthKind)}
                      options={[
                        { value: 'quick', label: 'Quick' },
                        { value: 'thorough', label: 'Thorough' },
                      ]}
                    />
                    <Button
                      variant="primary"
                      size="sm"
                      loading={submitting}
                      iconRight={<ArrowRight size={13} />}
                      onClick={() => void startResearch()}
                    >
                      Research
                    </Button>
                  </div>
                </div>
              </div>

              <div className="fn-row" style={{ justifyContent: 'space-between', marginTop: 10 }}>
                <span style={{ fontSize: 11.5, color: '#71717a' }}>
                  Press <Kbd>⌘</Kbd> <Kbd>↵</Kbd> to run
                </span>
                {healthError && (
                  <button
                    type="button"
                    onClick={() => setSettingsOpen(true)}
                    style={{
                      background: 'none',
                      border: 'none',
                      fontSize: 12,
                      color: '#dc2626',
                      cursor: 'pointer',
                      textDecoration: 'underline',
                    }}
                  >
                    Configure backend URL
                  </button>
                )}
              </div>

              <div className="fn-suggestions">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s.label}
                    type="button"
                    className="fn-suggestion-btn"
                    onClick={() => void startResearch(s.text)}
                  >
                    <div className="fn-suggestion-label">{s.label}</div>
                    <div className="fn-suggestion-text">{s.text}</div>
                  </button>
                ))}
              </div>
            </section>
          ) : (
            <div>
              <div className="fn-run-header">
                <div className="fn-row" style={{ gap: 8 }}>
                  <Badge tone="neutral">{activeRun.depth}</Badge>
                  <Badge
                    tone={
                      activeRun.status === 'completed'
                        ? 'success'
                        : activeRun.status === 'failed'
                          ? 'danger'
                          : 'info'
                    }
                    live={isRunning}
                  >
                    {activeRun.status}
                  </Badge>
                </div>
                <h1 className="fn-run-question">{activeRun.question}</h1>
              </div>

              <div className="fn-run-stats">
                <div className="fn-stat-card">
                  <div className="fn-stat-label">Total Sources</div>
                  <div className="fn-stat-value">
                    <NumberTicker value={activeRun.sources.length} />
                  </div>
                </div>
                <div className="fn-stat-card">
                  <div className="fn-stat-label">Open-Access PDFs</div>
                  <div className="fn-stat-value">
                    <NumberTicker value={pdfCount} />
                  </div>
                </div>
                <div className="fn-stat-card">
                  <div className="fn-stat-label">YouTube Videos</div>
                  <div className="fn-stat-value">
                    <NumberTicker value={ytCount} />
                  </div>
                </div>
                <div className="fn-stat-card">
                  <div className="fn-stat-label">Transcripts Extracted</div>
                  <div className="fn-stat-value">
                    <NumberTicker value={txCount} />
                  </div>
                </div>
              </div>

              {isRunning && (
                <ResearchAnimation
                  question={activeRun.question}
                  agents={activeRun.agents}
                />
              )}

              <div style={{ marginBottom: 18 }}>
                <SegmentedControl
                  variant="underline"
                  kind="tabs"
                  value={tab}
                  onChange={(v) => setTab(v as ActiveTab)}
                  options={[
                    { value: 'brief', label: 'Evidence Brief' },
                    { value: 'sources', label: 'Sources & Files', count: activeRun.sources.length },
                    { value: 'trace', label: 'Agent Trace', count: activeRun.tool_events.length },
                  ]}
                />
              </div>

              {tab === 'brief' &&
                (activeRun.brief ? (
                  <BriefView
                    runId={activeRun.id}
                    brief={activeRun.brief}
                    sources={activeRun.sources}
                    onFollowUp={(q) => void startResearch(q)}
                    onJumpToSource={handleJumpToSource}
                  />
                ) : (
                  <EmptyState
                    title={isRunning ? 'Agents are gathering evidence…' : 'No brief generated'}
                    text={
                      isRunning
                        ? 'Switch to the Agent Trace tab to watch LangGraph nodes run in real time.'
                        : activeRun.errors[0] || 'Check backend logs or refine your query.'
                    }
                    action={
                      <Button variant="secondary" size="sm" onClick={() => setTab('trace')}>
                        View Agent Trace
                      </Button>
                    }
                  />
                ))}

              {tab === 'sources' &&
                (activeRun.sources.length > 0 ? (
                  <SourcesView
                    sources={activeRun.sources}
                    highlightedIndex={highlightedSource}
                  />
                ) : (
                  <EmptyState
                    title={isRunning ? 'Collecting sources…' : 'No sources retrieved'}
                    text="Try broadening your research question or enabling more source types."
                  />
                ))}

              {tab === 'trace' && (
                <AgentTrace
                  status={activeRun.status}
                  agents={activeRun.agents}
                  toolEvents={activeRun.tool_events}
                  planQueries={activeRun.plan_queries}
                />
              )}
            </div>
          )}
        </div>
      </main>

      <SettingsDialog
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        health={health}
        onSaved={() => void refreshMeta()}
      />
      <SystemDesignDialog
        open={designOpen}
        onClose={() => setDesignOpen(false)}
      />
    </div>
  );
}
