import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';

export type ToastTone = 'info' | 'success' | 'warning' | 'error';

export interface ToastItem {
  id: string;
  title: string;
  description?: string;
  tone: ToastTone;
  durationMs: number;
  leaving?: boolean;
}

interface ToastContextValue {
  toast: {
    info: (title: string, description?: string, durationMs?: number) => void;
    success: (title: string, description?: string, durationMs?: number) => void;
    warning: (title: string, description?: string, durationMs?: number) => void;
    error: (title: string, description?: string, durationMs?: number) => void;
  };
  dismiss: (id: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

function ToastIcon({ tone }: { tone: ToastTone }) {
  if (tone === 'success') return <CheckCircle2 size={15} color="#059669" />;
  if (tone === 'error') return <AlertCircle size={15} color="#dc2626" />;
  if (tone === 'warning') return <AlertCircle size={15} color="#d97706" />;
  return <Info size={15} color="#2563eb" />;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const timers = useRef<Map<string, number>>(new Map());

  const removeNow = useCallback((id: string) => {
    const timer = timers.current.get(id);
    if (timer) {
      window.clearTimeout(timer);
      timers.current.delete(id);
    }
    setItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const dismiss = useCallback(
    (id: string) => {
      setItems((prev) =>
        prev.map((item) => (item.id === id ? { ...item, leaving: true } : item))
      );
      window.setTimeout(() => removeNow(id), 180);
    },
    [removeNow]
  );

  const push = useCallback(
    (tone: ToastTone, title: string, description?: string, durationMs?: number) => {
      const id = `toast_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      const ttl = durationMs ?? (tone === 'error' ? 5200 : 3400);
      setItems((prev) => [...prev.slice(-4), { id, title, description, tone, durationMs: ttl }]);
      const handle = window.setTimeout(() => dismiss(id), ttl);
      timers.current.set(id, handle);
    },
    [dismiss]
  );

  useEffect(() => {
    const activeTimers = timers.current;
    return () => {
      activeTimers.forEach((t) => window.clearTimeout(t));
      activeTimers.clear();
    };
  }, []);

  const value: ToastContextValue = {
    toast: {
      info: (title, desc, ms) => push('info', title, desc, ms),
      success: (title, desc, ms) => push('success', title, desc, ms),
      warning: (title, desc, ms) => push('warning', title, desc, ms),
      error: (title, desc, ms) => push('error', title, desc, ms),
    },
    dismiss,
  };

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="fn-toast-viewport" role="region" aria-label="Notifications" aria-live="polite">
        {items.map((item) => (
          <div
            key={item.id}
            className="fn-toast"
            data-tone={item.tone}
            data-leaving={item.leaving ? 'true' : 'false'}
            role={item.tone === 'error' ? 'alert' : 'status'}
          >
            <span className="fn-toast-icon" aria-hidden="true">
              <ToastIcon tone={item.tone} />
            </span>
            <div className="fn-toast-body">
              <div className="fn-toast-title">{item.title}</div>
              {item.description && <div className="fn-toast-desc">{item.description}</div>}
            </div>
            <button
              type="button"
              className="fn-toast-close"
              onClick={() => dismiss(item.id)}
              aria-label="Dismiss notification"
            >
              <X size={13} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error('useToast must be used within a ToastProvider');
  }
  return ctx.toast;
}
