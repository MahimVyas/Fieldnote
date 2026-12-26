import { useState } from 'react';
import { BookOpen, ExternalLink, FileText, Globe, PlaySquare, ScrollText } from 'lucide-react';
import { Badge } from '@/components/ui/badge-clean';
import { Button } from '@/components/ui/button-clean';
import { CodeBlock } from '@/components/ui/code-block-clean';
import { SegmentedControl } from '@/components/ui/segmented-control-clean';
import { useToast } from '@/components/Toast';
import { api } from '@/api';
import type { EvidenceSource, SourceKind, TranscriptSnippet } from '@/types';

function formatTime(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = Math.floor(seconds % 60);
  return `${mins}:${String(secs).padStart(2, '0')}`;
}

function buildBibtex(src: EvidenceSource, idx: number): string {
  const key = `fieldnote${src.year || 2026}_${idx + 1}`;
  const author = src.authors.length ? src.authors.join(' and ') : src.provider;
  return `@article{${key},\n  title = {${src.title}},\n  author = {${author}},\n  year = {${src.year || 2026}},\n  url = {${src.url}}\n}`;
}

export function SourcesView({
  sources,
  highlightedIndex,
}: {
  sources: EvidenceSource[];
  highlightedIndex: number | null;
}) {
  const [filter, setFilter] = useState<'all' | SourceKind>('all');
  const [expandedTx, setExpandedTx] = useState<Record<string, TranscriptSnippet[]>>({});
  const [loadingTx, setLoadingTx] = useState<Record<string, boolean>>({});
  const [openBibtex, setOpenBibtex] = useState<Record<string, boolean>>({});
  const [openPreview, setOpenPreview] = useState<Record<string, boolean>>({});
  const toast = useToast();

  const filtered =
    filter === 'all' ? sources : sources.filter((s) => s.kind === filter);

  const countOf = (kind: SourceKind) => sources.filter((s) => s.kind === kind).length;

  const toggleTranscript = async (src: EvidenceSource) => {
    if (!src.video_id) return;
    if (expandedTx[src.id]) {
      setExpandedTx((prev) => {
        const next = { ...prev };
        delete next[src.id];
        return next;
      });
      return;
    }
    if (src.transcript_snippets?.length) {
      setExpandedTx((prev) => ({ ...prev, [src.id]: src.transcript_snippets }));
      return;
    }
    setLoadingTx((prev) => ({ ...prev, [src.id]: true }));
    try {
      const lines = await api.getTranscript(src.video_id);
      setExpandedTx((prev) => ({ ...prev, [src.id]: lines }));
      toast.success('Transcript loaded', `${lines.length} timestamped lines fetched.`);
    } catch {
      setExpandedTx((prev) => ({ ...prev, [src.id]: [] }));
      toast.warning('Transcript unavailable', 'This video does not expose English captions.');
    } finally {
      setLoadingTx((prev) => ({ ...prev, [src.id]: false }));
    }
  };

  return (
    <div className="fn-stack" style={{ gap: 14 }}>
      <SegmentedControl
        variant="tray"
        size="sm"
        value={filter}
        onChange={(v) => setFilter(v as 'all' | SourceKind)}
        options={[
          { value: 'all', label: 'All', count: sources.length },
          { value: 'papers', label: 'Papers & PDFs', count: countOf('papers') },
          { value: 'youtube', label: 'YouTube', count: countOf('youtube') },
          { value: 'docs', label: 'Docs', count: countOf('docs') },
          { value: 'web', label: 'Web', count: countOf('web') },
          ...(countOf('files') ? [{ value: 'files' as const, label: 'Files', count: countOf('files') }] : []),
        ]}
      />

      <div className="fn-sources-grid">
        {filtered.map((src) => {
          const globalIdx = sources.findIndex((s) => s.id === src.id);
          const isHighlighted = highlightedIndex === globalIdx;
          const isPdfUrl = src.pdf_url ? api.documentUrl(src.pdf_url) : null;
          const resolvedPdf = src.pdf_url
            ? /^https?:\/\//i.test(src.pdf_url)
              ? src.pdf_url
              : isPdfUrl
            : null;
          const resolvedUrl = /^https?:\/\//i.test(src.url)
            ? src.url
            : api.documentUrl(src.url.replace('/api/documents/', ''));

          return (
            <article
              key={src.id}
              id={`source-${globalIdx}`}
              className="fn-source-card"
              style={
                isHighlighted
                  ? { boxShadow: '0 0 0 1.5px #111827, 0 8px 20px -8px rgba(17,24,39,0.16)' }
                  : undefined
              }
            >
              <div className="fn-source-top">
                <div style={{ minWidth: 0 }}>
                  <div className="fn-row" style={{ gap: 6, marginBottom: 6 }}>
                    <span className="fn-cite-pill" style={{ marginLeft: 0 }}>
                      {globalIdx + 1}
                    </span>
                    <Badge
                      tone={
                        src.kind === 'papers'
                          ? 'purple'
                          : src.kind === 'youtube'
                            ? 'danger'
                            : src.kind === 'docs'
                              ? 'info'
                              : src.kind === 'files'
                                ? 'success'
                                : 'neutral'
                      }
                    >
                      {src.kind === 'papers'
                        ? 'Paper'
                        : src.kind === 'youtube'
                          ? 'YouTube'
                          : src.kind === 'docs'
                            ? 'Docs'
                            : src.kind === 'files'
                              ? 'Local File'
                              : 'Web'}
                    </Badge>
                    <Badge tone="neutral">{src.provider}</Badge>
                    {src.pdf_extracted && <Badge tone="success">PDF Extracted</Badge>}
                    {!src.pdf_extracted && src.pdf_url && <Badge tone="info">PDF Available</Badge>}
                    {src.transcript_available && <Badge tone="success">Transcript Ready</Badge>}
                  </div>
                  <h3 className="fn-source-title">
                    <a href={resolvedUrl} target="_blank" rel="noreferrer">
                      {src.title}
                    </a>
                  </h3>
                  <div className="fn-source-meta" style={{ marginTop: 4 }}>
                    {src.authors.length > 0 && <span>{src.authors.slice(0, 3).join(', ')}</span>}
                    {src.channel && <span>{src.channel}</span>}
                    {src.duration && <span>· {src.duration}</span>}
                    {src.year && <span>· {src.year}</span>}
                    {src.citation_count != null && <span>· {src.citation_count.toLocaleString()} citations</span>}
                    <span>· relevance {Math.round(src.relevance_score * 100)}%</span>
                  </div>
                </div>
              </div>

              {src.kind === 'youtube' && src.thumbnail_url ? (
                <div className="fn-yt-embed">
                  <a href={src.url} target="_blank" rel="noreferrer">
                    <img src={src.thumbnail_url} alt={src.title} className="fn-yt-thumb" />
                  </a>
                  <p className="fn-source-excerpt">{src.excerpt}</p>
                </div>
              ) : (
                <p className="fn-source-excerpt">{src.excerpt}</p>
              )}

              <div className="fn-row" style={{ gap: 6, marginTop: 2 }}>
                <a href={resolvedUrl} target="_blank" rel="noreferrer" style={{ textDecoration: 'none' }}>
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={
                      src.kind === 'youtube' ? (
                        <PlaySquare size={13} />
                      ) : src.kind === 'docs' ? (
                        <BookOpen size={13} />
                      ) : (
                        <Globe size={13} />
                      )
                    }
                    iconRight={<ExternalLink size={12} />}
                  >
                    Open Source
                  </Button>
                </a>

                {resolvedPdf && (
                  <a href={resolvedPdf} target="_blank" rel="noreferrer" style={{ textDecoration: 'none' }}>
                    <Button variant="primary" size="sm" icon={<FileText size={13} />}>
                      Open PDF
                    </Button>
                  </a>
                )}

                {src.kind === 'youtube' && src.video_id && (
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={loadingTx[src.id]}
                    icon={<ScrollText size={13} />}
                    onClick={() => toggleTranscript(src)}
                  >
                    {expandedTx[src.id] ? 'Hide Transcript' : 'Transcript'}
                  </Button>
                )}

                {src.full_text_preview && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      setOpenPreview((p) => ({ ...p, [src.id]: !p[src.id] }))
                    }
                  >
                    {openPreview[src.id] ? 'Hide Extracted Text' : 'Extracted Text'}
                  </Button>
                )}

                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    setOpenBibtex((p) => ({ ...p, [src.id]: !p[src.id] }))
                  }
                >
                  {openBibtex[src.id] ? 'Hide BibTeX' : 'Cite'}
                </Button>
              </div>

              {expandedTx[src.id] && (
                <div className="fn-transcript-box">
                  {expandedTx[src.id].length === 0 ? (
                    <span style={{ color: '#71717a' }}>No English transcript available for this video.</span>
                  ) : (
                    expandedTx[src.id].map((line, i) => (
                      <div key={i} className="fn-transcript-line">
                        <a
                          href={`${src.url}&t=${Math.floor(line.start)}s`}
                          target="_blank"
                          rel="noreferrer"
                          className="fn-ts"
                        >
                          {formatTime(line.start)}
                        </a>
                        <span>{line.text}</span>
                      </div>
                    ))
                  )}
                </div>
              )}

              {openPreview[src.id] && src.full_text_preview && (
                <div
                  className="fn-transcript-box"
                  style={{ whiteSpace: 'pre-wrap', fontFamily: 'var(--font-sans)' }}
                >
                  {src.full_text_preview}
                </div>
              )}

              {openBibtex[src.id] && (
                <CodeBlock
                  language="bibtex"
                  code={buildBibtex(src, globalIdx)}
                  filename={`source-${globalIdx + 1}.bib`}
                />
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
