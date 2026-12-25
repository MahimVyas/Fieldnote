import type {
  DepthKind,
  DocumentItem,
  HealthResponse,
  ResearchRun,
  ResearchRunSummary,
  SourceKind,
  TranscriptSnippet,
} from './types';

const STORAGE_KEY = 'fieldnote_api_base_url';

export function getApiBaseUrl(): string {
  const override = typeof window !== 'undefined' ? window.localStorage.getItem(STORAGE_KEY) : null;
  if (override && override.trim()) {
    return override.trim().replace(/\/+$/, '');
  }
  const envUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;
  if (envUrl && envUrl.trim()) {
    return envUrl.trim().replace(/\/+$/, '');
  }
  return '';
}

export function setApiBaseUrl(url: string): void {
  const cleaned = url.trim().replace(/\/+$/, '');
  if (!cleaned) {
    window.localStorage.removeItem(STORAGE_KEY);
  } else {
    window.localStorage.setItem(STORAGE_KEY, cleaned);
  }
}

export function resolveApiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  const base = getApiBaseUrl();
  return `${base}${path.startsWith('/') ? path : `/${path}`}`;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(resolveApiUrl(path), init);
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore non-json errors
    }
    throw new Error(detail);
  }
  if (resp.status === 204) return undefined as T;
  return resp.json() as Promise<T>;
}

export const api = {
  health: () => apiFetch<HealthResponse>('/api/health'),
  listRuns: () => apiFetch<ResearchRunSummary[]>('/api/runs'),
  getRun: (id: string) => apiFetch<ResearchRun>(`/api/runs/${id}`),
  createRun: (payload: { question: string; sources: SourceKind[]; depth: DepthKind }) =>
    apiFetch<ResearchRun>('/api/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteRun: (id: string) => apiFetch<void>(`/api/runs/${id}`, { method: 'DELETE' }),
  exportUrl: (id: string, format: 'md' | 'json') =>
    resolveApiUrl(`/api/runs/${id}/export?format=${format}`),
  getTranscript: (videoId: string) =>
    apiFetch<TranscriptSnippet[]>(`/api/youtube/${videoId}/transcript`),
  listDocuments: () => apiFetch<DocumentItem[]>('/api/documents'),
  uploadDocument: async (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return apiFetch<DocumentItem>('/api/documents/upload', {
      method: 'POST',
      body: form,
    });
  },
  deleteDocument: (filename: string) =>
    apiFetch<void>(`/api/documents/${encodeURIComponent(filename)}`, { method: 'DELETE' }),
  documentUrl: (filename: string) =>
    resolveApiUrl(`/api/documents/${encodeURIComponent(filename)}`),
};

export interface StreamHandlers {
  onAgent?: (data: ResearchRun['agents'][number]) => void;
  onTool?: (data: ResearchRun['tool_events'][number]) => void;
  onComplete?: (run: ResearchRun) => void;
  onError?: (err: Error) => void;
}

export function subscribeToRun(runId: string, handlers: StreamHandlers): () => void {
  const es = new EventSource(resolveApiUrl(`/api/runs/${runId}/events`));
  let closed = false;

  es.onmessage = (event) => {
    try {
      const envelope = JSON.parse(event.data) as { type: string; data: unknown };
      if (envelope.type === 'agent') {
        handlers.onAgent?.(envelope.data as ResearchRun['agents'][number]);
      } else if (envelope.type === 'tool') {
        handlers.onTool?.(envelope.data as ResearchRun['tool_events'][number]);
      } else if (envelope.type === 'complete') {
        handlers.onComplete?.(envelope.data as ResearchRun);
        closed = true;
        es.close();
      }
    } catch {
      // ignore malformed keep-alives
    }
  };

  es.onerror = () => {
    if (!closed) {
      closed = true;
      es.close();
      // Fall back to polling final run state
      api
        .getRun(runId)
        .then((run) => {
          if (run.status === 'completed' || run.status === 'failed') {
            handlers.onComplete?.(run);
          } else {
            handlers.onError?.(new Error('Live stream disconnected.'));
          }
        })
        .catch((err) => handlers.onError?.(err instanceof Error ? err : new Error(String(err))));
    }
  };

  return () => {
    closed = true;
    es.close();
  };
}
