import { Bot, CheckCircle2, FileSearch, Globe, PlaySquare, Sparkles, XCircle } from 'lucide-react';
import { Badge } from '@/components/ui/badge-clean';
import { Card, CardContent, CardHeader } from '@/components/ui/card-clean';
import { ThinkingLoader } from '@/components/ui/thinking-loader-clean';
import { ToolCallCard, ToolCallGroup } from '@/components/ui/tool-call-card-clean';
import type { AgentStep, RunStatus, ToolEvent } from '@/types';

function agentIcon(node: string) {
  if (node === 'papers_agent') return <FileSearch size={14} />;
  if (node === 'youtube_agent') return <PlaySquare size={14} />;
  if (node === 'docs_web_agent') return <Globe size={14} />;
  if (node === 'synthesizer') return <Sparkles size={14} />;
  return <Bot size={14} />;
}

function statusTone(status: AgentStep['status']) {
  if (status === 'completed') return 'success';
  if (status === 'running') return 'info';
  if (status === 'failed') return 'danger';
  return 'neutral';
}

export function AgentTrace({
  status,
  agents,
  toolEvents,
  planQueries,
}: {
  status: RunStatus;
  agents: AgentStep[];
  toolEvents: ToolEvent[];
  planQueries: Record<string, string[]>;
}) {
  const isDone = status === 'completed' || status === 'failed' || status === 'cancelled';
  const runningAgent = agents.find((a) => a.status === 'running');
  const phases = [
    'Planning research queries',
    'Searching arXiv, OpenAlex & PDFs',
    'Extracting YouTube transcripts',
    'Reading documentation & web',
    'Synthesizing cited brief',
  ];
  const activePhase = runningAgent
    ? Math.max(
        0,
        ['planner', 'papers_agent', 'youtube_agent', 'docs_web_agent', 'synthesizer'].indexOf(
          runningAgent.node
        )
      )
    : isDone
      ? phases.length - 1
      : 0;

  return (
    <div className="fn-stack">
      <div className="fn-row" style={{ justifyContent: 'space-between' }}>
        <ThinkingLoader
          phases={phases}
          phase={isDone ? undefined : activePhase}
          done={isDone}
          doneLabel={(s) =>
            status === 'failed' ? `Run failed after ${s}s` : `Completed in ${s}s`
          }
          size="md"
        />
        <div className="fn-row">
          <Badge tone={status === 'completed' ? 'success' : status === 'failed' ? 'danger' : 'info'} live={!isDone}>
            {status.toUpperCase()}
          </Badge>
        </div>
      </div>

      <Card>
        <CardHeader
          title="LangGraph Multi-Agent Pipeline"
          description="Parallel fan-out from Query Planner into specialist retrieval agents, reviewed and synthesized."
          titleAs="h3"
        />
        <CardContent>
          <div className="fn-stack" style={{ gap: 8 }}>
            {agents.map((agent) => (
              <div
                key={agent.node}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                  padding: '10px 12px',
                  borderRadius: 9,
                  background: 'var(--bg)',
                  border: '1px solid var(--border)',
                }}
              >
                <div className="fn-row" style={{ gap: 10, minWidth: 0 }}>
                  <span style={{ color: 'var(--text-secondary)', display: 'inline-flex' }}>
                    {agent.status === 'completed' ? (
                      <CheckCircle2 size={15} color="#059669" />
                    ) : agent.status === 'failed' ? (
                      <XCircle size={15} color="#dc2626" />
                    ) : (
                      agentIcon(agent.node)
                    )}
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)' }}>
                      {agent.name}
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                      {agent.error || agent.summary || (agent.status === 'skipped' ? 'Not selected' : 'Waiting in graph…')}
                    </div>
                  </div>
                </div>
                <div className="fn-row" style={{ flexShrink: 0 }}>
                  {agent.duration_ms != null && (
                    <span style={{ fontSize: 11.5, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                      {(agent.duration_ms / 1000).toFixed(1)}s
                    </span>
                  )}
                  <Badge tone={statusTone(agent.status)} live={agent.status === 'running'}>
                    {agent.status}
                  </Badge>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {toolEvents.length > 0 && (
        <ToolCallGroup
          label={`Executed ${toolEvents.length} tool call${toolEvents.length === 1 ? '' : 's'}`}
          runningLabel="Running retrieval tools…"
          defaultOpen={!isDone}
        >
          {toolEvents.map((ev) => (
            <ToolCallCard
              key={ev.id}
              name={ev.tool}
              summary={ev.output_summary || ev.input_summary}
              status={ev.status === 'completed' ? 'success' : ev.status === 'failed' ? 'error' : 'running'}
              duration={ev.duration_ms ?? undefined}
              args={{ agent: ev.agent, input: ev.input_summary }}
              result={ev.output_summary ?? undefined}
              error={ev.status === 'failed' ? ev.output_summary ?? 'Tool failed' : undefined}
            />
          ))}
        </ToolCallGroup>
      )}

      {Object.keys(planQueries).length > 0 && (
        <Card>
          <CardHeader title="Generated Search Plan" description="Sub-queries dispatched per specialist agent." titleAs="h4" />
          <CardContent>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
              {Object.entries(planQueries).map(([key, queries]) => (
                <div
                  key={key}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 8,
                    background: 'var(--bg)',
                    border: '1px solid var(--border)',
                  }}
                >
                  <div style={{ fontSize: 11, fontWeight: 600, textTransform: 'uppercase', color: 'var(--text-muted)', marginBottom: 6 }}>
                    {key}
                  </div>
                  {queries.map((q) => (
                    <div key={q} style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginBottom: 4 }}>
                      “{q}”
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
