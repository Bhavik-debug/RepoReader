import React, { useEffect, useRef } from 'react';
import { AlertTriangle, CheckCircle2, CircleDashed, Loader2, XCircle } from 'lucide-react';

export function Spinner({ size = 14, label }) {
  return (
    <span className="spinner" role="status" aria-live="polite">
      <Loader2 size={size} className="spin" aria-hidden="true" />
      {label && <span>{label}</span>}
    </span>
  );
}

export function StatusBadge({ status }) {
  const map = {
    READY: { cls: 'ok', icon: <CheckCircle2 size={12} aria-hidden="true" />, text: 'Ready' },
    INDEXING: { cls: 'busy', icon: <CircleDashed size={12} className="spin" aria-hidden="true" />, text: 'Indexing' },
    FAILED: { cls: 'err', icon: <XCircle size={12} aria-hidden="true" />, text: 'Failed' },
  };
  const s = map[status] || map.FAILED;
  return <span className={`badge badge-${s.cls}`}>{s.icon}{s.text}</span>;
}

export function ErrorBanner({ children, onRetry }) {
  if (!children) return null;
  return (
    <div className="banner banner-err" role="alert">
      <AlertTriangle size={14} aria-hidden="true" />
      <span>{children}</span>
      {onRetry && <button type="button" className="btn btn-ghost btn-sm" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function EmptyState({ icon, title, children, action }) {
  return (
    <div className="empty">
      {icon}
      <h2>{title}</h2>
      {children && <div className="empty-body">{children}</div>}
      {action}
    </div>
  );
}

export function ProgressBar({ progress }) {
  if (!progress) return null;
  const pct = progress.total > 0 ? Math.min(100, Math.round((progress.done / progress.total) * 100)) : null;
  return (
    <div className="progress" aria-live="polite">
      <div className="progress-label">
        <span>{progress.message || progress.phase}</span>
        {pct !== null && <span className="mono">{pct}%</span>}
      </div>
      <div className="progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct ?? undefined}>
        <div className={`progress-fill ${pct === null ? 'indeterminate' : ''}`} style={pct !== null ? { width: `${pct}%` } : undefined} />
      </div>
    </div>
  );
}

// Accessible modal dialog: focus trap-lite (focus first button), Esc closes, click outside closes.
export function Dialog({ title, children, onClose, actions }) {
  const ref = useRef(null);
  useEffect(() => {
    const prev = document.activeElement;
    ref.current?.querySelector('button, [href], input, textarea, select')?.focus();
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('keydown', onKey); prev?.focus?.(); };
  }, [onClose]);
  return (
    <div className="backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="dialog-title" ref={ref}>
        <h2 id="dialog-title">{title}</h2>
        <div className="dialog-body">{children}</div>
        <div className="dialog-actions">{actions}</div>
      </div>
    </div>
  );
}
