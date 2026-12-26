import { FileSearch, Globe, PlaySquare, Sparkles } from 'lucide-react';
import { Badge } from '@/components/ui/badge-clean';
import { ThinkingLoader } from '@/components/ui/thinking-loader-clean';
import type { AgentStep } from '@/types';

const STAGES = [
  { key: 'papers_agent', label: 'Papers & PDFs', icon: FileSearch },
  { key: 'youtube_agent', label: 'YouTube Transcripts', icon: PlaySquare },
  { key: 'docs_web_agent', label: 'Docs & Web', icon: Globe },
  { key: 'synthesizer', label: 'AI Summary', icon: Sparkles },
];

export function ResearchAnimation({
  question,
  agents,
}: {
  question: string;
  agents: AgentStep[];
}) {
  const running = agents.find((a) => a.status === 'running');
  const completedCount = agents.filter(
    (a) => a.status === 'completed' || a.status === 'skipped'
  ).length;
  const totalExpected = Math.max(agents.length, 5);
  const progress = Math.min(96, Math.max(12, Math.round((completedCount / totalExpected) * 100)));

  const phases = [
    'Planning research queries',
    'Searching arXiv, OpenAlex & PDFs',
    'Extracting YouTube transcripts',
    'Reading official documentation',
    'Synthesizing AI summary & bullets',
  ];

  const activePhase = running
    ? Math.max(
        0,
        ['planner', 'papers_agent', 'youtube_agent', 'docs_web_agent', 'synthesizer'].indexOf(
          running.node
        )
      )
    : 0;

  return (
    <div className="fn-research-anim" aria-live="polite">
      <div className="fn-research-anim-top">
        <div className="fn-orbit" aria-hidden="true">
          <span className="fn-orbit-ring" />
          <span className="fn-orbit-ring fn-orbit-ring-2" />
          <span className="fn-orbit-core" />
        </div>
        <div style={{ minWidth: 0, flex: 1 }}>
          <div className="fn-row" style={{ gap: 8, marginBottom: 4 }}>
            <ThinkingLoader phases={phases} phase={activePhase} variant="plain" size="md" />
            <Badge tone="info" live>
              {progress}%
            </Badge>
          </div>
          <div className="fn-research-anim-sub">
            LangGraph agents are actively searching and verifying sources for “{question}”
          </div>
        </div>
      </div>

      <div className="fn-progress-track" aria-hidden="true">
        <div className="fn-progress-bar" style={{ width: `${progress}%` }} />
      </div>

      <div className="fn-stage-grid">
        {STAGES.map((stage) => {
          const Icon = stage.icon;
          const match = agents.find((a) => a.node === stage.key);
          const state = match?.status ?? 'queued';
          return (
            <div key={stage.key} className="fn-stage-chip" data-state={state}>
              <Icon size={13} />
              <span>{stage.label}</span>
              {state === 'running' && <span className="fn-stage-pulse" aria-hidden="true" />}
              {state === 'completed' && (
                <span className="fn-stage-count">{match?.sources_found ?? 0}</span>
              )}
            </div>
          );
        })}
      </div>

      <div className="fn-shimmer-lines" aria-hidden="true">
        <div className="fn-shimmer-line" style={{ width: '92%' }} />
        <div className="fn-shimmer-line" style={{ width: '78%' }} />
        <div className="fn-shimmer-line" style={{ width: '64%' }} />
      </div>
    </div>
  );
}
