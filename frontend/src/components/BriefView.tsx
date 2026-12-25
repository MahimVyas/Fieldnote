import { useState } from 'react';
import { ArrowUpRight, Check, Copy, Download, Sparkles } from 'lucide-react';
import { Badge } from '@/components/ui/badge-clean';
import { Button } from '@/components/ui/button-clean';
import { Card, CardContent, CardHeader } from '@/components/ui/card-clean';
import { Separator } from '@/components/ui/separator-clean';
import { api } from '@/api';
import type { EvidenceSource, ResearchBrief } from '@/types';

function confidenceTone(c: 'high' | 'medium' | 'low') {
  if (c === 'high') return 'success';
  if (c === 'medium') return 'info';
  return 'warning';
}

export function BriefView({
  runId,
  brief,
  sources,
  onFollowUp,
  onJumpToSource,
}: {
  runId: string;
  brief: ResearchBrief;
  sources: EvidenceSource[];
  onFollowUp: (question: string) => void;
  onJumpToSource: (index: number) => void;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(brief.markdown || brief.summary);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="fn-stack" style={{ gap: 16 }}>
      <Card>
        <CardHeader
          title={brief.title}
          description={`Synthesized via ${brief.synthesis_engine}${brief.synthesis_model ? ` · ${brief.synthesis_model}` : ''} · ${brief.grounded_citation_count} grounded citations`}
          titleAs="h2"
          action={
            <div className="fn-row" style={{ gap: 6 }}>
              <Button
                variant="secondary"
                size="sm"
                icon={copied ? <Check size={13} /> : <Copy size={13} />}
                onClick={handleCopy}
              >
                {copied ? 'Copied' : 'Copy MD'}
              </Button>
              <a href={api.exportUrl(runId, 'md')} download style={{ textDecoration: 'none' }}>
                <Button variant="secondary" size="sm" icon={<Download size={13} />}>
                  Export
                </Button>
              </a>
            </div>
          }
        />
        <CardContent>
          <div className="fn-brief-prose">
            <p>{brief.summary}</p>
          </div>
        </CardContent>
      </Card>

      {brief.findings.length > 0 && (
        <Card>
          <CardHeader
            title="Key Findings"
            description="Every claim links directly to the retrieved source index."
            titleAs="h3"
          />
          <CardContent>
            <ul className="fn-finding-list">
              {brief.findings.map((finding, idx) => (
                <li key={idx} className="fn-finding-item">
                  <div style={{ minWidth: 0 }}>
                    <span>{finding.claim}</span>
                    {finding.citations.map((cite) => {
                      const target = sources[cite - 1];
                      return (
                        <button
                          key={cite}
                          type="button"
                          className="fn-cite-pill"
                          title={target ? target.title : `Source ${cite}`}
                          onClick={() => onJumpToSource(cite - 1)}
                        >
                          {cite}
                        </button>
                      );
                    })}
                  </div>
                  <Badge tone={confidenceTone(finding.confidence)}>{finding.confidence}</Badge>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {(brief.takeaways.length > 0 || brief.gaps.length > 0) && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
            gap: 12,
          }}
        >
          {brief.takeaways.length > 0 && (
            <Card>
              <CardHeader title="Actionable Takeaways" titleAs="h3" />
              <CardContent>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13.5, lineHeight: 1.6, color: '#27272a' }}>
                  {brief.takeaways.map((t, i) => (
                    <li key={i} style={{ marginBottom: 6 }}>
                      {t}
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}
          {brief.gaps.length > 0 && (
            <Card>
              <CardHeader title="Evidence Gaps & Caveats" titleAs="h3" />
              <CardContent>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13.5, lineHeight: 1.6, color: '#52525b' }}>
                  {brief.gaps.map((g, i) => (
                    <li key={i} style={{ marginBottom: 6 }}>
                      {g}
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {brief.self_test.length > 0 && (
        <Card>
          <CardHeader title="Quick Comprehension Check" description="Verify your grasp of the findings." titleAs="h3" />
          <CardContent>
            <div className="fn-stack" style={{ gap: 10 }}>
              {brief.self_test.map((item, idx) => (
                <div key={idx}>
                  <div style={{ fontSize: 13.5, fontWeight: 600, marginBottom: 4 }}>{item.question}</div>
                  <div style={{ fontSize: 13, color: '#52525b', lineHeight: 1.55 }}>{item.answer}</div>
                  {idx < brief.self_test.length - 1 && (
                    <div style={{ marginTop: 10 }}>
                      <Separator />
                    </div>
                  )}
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {brief.follow_up_questions.length > 0 && (
        <Card>
          <CardHeader
            title="Dig Deeper"
            description="Launch a focused follow-up run with the same multi-agent pipeline."
            titleAs="h3"
            icon={<Sparkles size={15} />}
          />
          <CardContent>
            <div className="fn-stack" style={{ gap: 8 }}>
              {brief.follow_up_questions.map((q, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => onFollowUp(q)}
                  className="fn-suggestion-btn"
                  style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}
                >
                  <span style={{ fontSize: 13, fontWeight: 500, color: '#111827' }}>{q}</span>
                  <ArrowUpRight size={14} color="#71717a" />
                </button>
              ))}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
