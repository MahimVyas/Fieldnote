import { useEffect, useRef, useState } from 'react';
import { Trash2, Upload, X } from 'lucide-react';
import { Badge } from '@/components/ui/badge-clean';
import { Button } from '@/components/ui/button-clean';
import { Separator } from '@/components/ui/separator-clean';
import { useToast } from '@/components/Toast';
import { api, getApiBaseUrl, setApiBaseUrl } from '@/api';
import type { DocumentItem, HealthResponse } from '@/types';

export function SettingsDialog({
  open,
  onClose,
  health,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  health: HealthResponse | null;
  onSaved: () => void;
}) {
  const [urlInput, setUrlInput] = useState(getApiBaseUrl());
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const toast = useToast();

  useEffect(() => {
    if (!open) return;
    setUrlInput(getApiBaseUrl());
    setError(null);
    api.listDocuments().then(setDocs).catch(() => setDocs([]));
  }, [open]);

  if (!open) return null;

  const handleSave = () => {
    setApiBaseUrl(urlInput);
    toast.success('Settings saved', urlInput.trim() ? `Backend set to ${urlInput.trim()}` : 'Using default backend proxy.');
    onSaved();
    onClose();
  };

  const handleUpload = async (file: File) => {
    setUploading(true);
    setError(null);
    try {
      await api.uploadDocument(file);
      const updated = await api.listDocuments();
      setDocs(updated);
      toast.success('File uploaded', `${file.name} is ready for the Document Reader agent.`);
      onSaved();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Upload failed.';
      setError(msg);
      toast.error('Upload failed', msg);
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteDoc = async (name: string) => {
    try {
      await api.deleteDocument(name);
      setDocs((prev) => prev.filter((d) => d.filename !== name));
      toast.info('File removed', `${name} was deleted.`);
      onSaved();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Delete failed.';
      setError(msg);
      toast.error('Delete failed', msg);
    }
  };

  return (
    <div className="fn-modal-backdrop" onClick={onClose}>
      <div className="fn-modal" onClick={(e) => e.stopPropagation()}>
        <div className="fn-row" style={{ justifyContent: 'space-between', marginBottom: 14 }}>
          <div>
            <div style={{ fontSize: 15, fontWeight: 650 }}>Backend & Documents</div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              Connect to your Render FastAPI backend and manage uploaded PDFs/notes.
            </div>
          </div>
          <Button variant="ghost" size="sm" icon={<X size={15} />} onClick={onClose} aria-label="Close" />
        </div>

        <div style={{ marginBottom: 14 }}>
          <label className="fn-field-label" htmlFor="api-base-url">
            Backend API URL (leave empty for local proxy)
          </label>
          <input
            id="api-base-url"
            className="fn-input"
            placeholder="https://fieldnote-backend.onrender.com"
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
          />
          {health && (
            <div className="fn-row" style={{ marginTop: 8, gap: 6 }}>
              <Badge tone="success" dot>
                Connected v{health.version}
              </Badge>
              <Badge tone="neutral">LLM: {health.llm_provider}</Badge>
              <Badge tone="neutral">Search: {health.search_provider}</Badge>
            </div>
          )}
        </div>

        <Separator />

        <div style={{ marginTop: 14 }}>
          <div className="fn-row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
            <span className="fn-field-label" style={{ margin: 0 }}>
              Uploaded Research Files (.pdf, .md, .txt)
            </span>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.md,.txt,.markdown"
              style={{ display: 'none' }}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void handleUpload(file);
                e.target.value = '';
              }}
            />
            <Button
              variant="secondary"
              size="sm"
              loading={uploading}
              icon={<Upload size={13} />}
              onClick={() => fileRef.current?.click()}
            >
              Upload File
            </Button>
          </div>

          {error && <div className="fn-error-banner">{error}</div>}

          {docs.length === 0 ? (
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)', padding: '8px 0' }}>
              No local documents uploaded yet.
            </div>
          ) : (
            <div className="fn-stack" style={{ gap: 6, maxHeight: 160, overflowY: 'auto' }}>
              {docs.map((d) => (
                <div
                  key={d.filename}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '6px 9px',
                    borderRadius: 7,
                    background: 'var(--bg)',
                    border: '1px solid var(--border)',
                    fontSize: 12.5,
                    color: 'var(--text)',
                  }}
                >
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {d.filename}{' '}
                    <span style={{ color: 'var(--text-muted)' }}>({(d.size_bytes / 1024).toFixed(1)} KB)</span>
                  </span>
                  <Button
                    variant="ghost"
                    size="sm"
                    icon={<Trash2 size={13} />}
                    onClick={() => handleDeleteDoc(d.filename)}
                    aria-label={`Delete ${d.filename}`}
                  />
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="fn-row" style={{ justifyContent: 'flex-end', marginTop: 18 }}>
          <Button variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="sm" onClick={handleSave}>
            Save Settings
          </Button>
        </div>
      </div>
    </div>
  );
}
