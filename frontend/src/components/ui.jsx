// RepoReader UI kit: every view composes these instead of one-off styled elements.
import React, { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Check, CheckCircle2, CircleDashed, Copy, Info, Loader2, RefreshCw, X, XCircle } from 'lucide-react';
import { splitPath } from '../lib/format';

export function Button({ variant = 'secondary', size = 'md', icon: Icon, children, className = '', loading, ...rest }) {
  return (
    <button type="button" className={`btn btn-${variant} btn-${size} ${className}`} disabled={loading || rest.disabled} {...rest}>
      {loading ? <Loader2 size={14} className="spin" aria-hidden="true" /> : Icon && <Icon size={14} aria-hidden="true" />}
      {children}
    </button>
  );
}

export function IconButton({ icon: Icon, label, size = 16, tooltip = true, className = '', ...rest }) {
  const btn = (
    <button type="button" className={`icon-btn ${className}`} aria-label={label} {...rest}>
      <Icon size={size} aria-hidden="true" />
    </button>
  );
  return tooltip ? <Tooltip text={label}>{btn}</Tooltip> : btn;
}

// CSS tooltip, shown on hover and on keyboard focus; the text is also the accessible description.
export function Tooltip({ text, children, side = 'bottom' }) {
  const id = useId();
  if (!text) return children;
  return (
    <span className={`tip tip-${side}`}>
      {React.cloneElement(children, { 'aria-describedby': id })}
      <span role="tooltip" id={id} className="tip-bubble">{text}</span>
    </span>
  );
}

export function Kbd({ children }) {
  return <kbd className="kbd">{children}</kbd>;
}

export function Spinner({ size = 14, label }) {
  return (
    <span className="spinner" role="status">
      <Loader2 size={size} className="spin" aria-hidden="true" />
      {label ? <span>{label}</span> : <span className="sr-only">Loading</span>}
    </span>
  );
}

const STATUS = {
  READY: { tone: 'ok', icon: CheckCircle2, text: 'Indexed' },
  INDEXING: { tone: 'busy', icon: CircleDashed, text: 'Indexing', spin: true },
  SYNCING: { tone: 'busy', icon: RefreshCw, text: 'Syncing', spin: true },
  FAILED: { tone: 'err', icon: XCircle, text: 'Failed' },
  NEEDS_SYNC: { tone: 'warn', icon: AlertTriangle, text: 'Needs sync' },
};

export function StatusPill({ status, compact }) {
  const s = STATUS[status] || STATUS.FAILED;
  const Icon = s.icon;
  return (
    <span className={`pill pill-${s.tone}`} title={compact ? s.text : undefined}>
      <Icon size={12} className={s.spin ? 'spin' : ''} aria-hidden="true" />
      {compact ? <span className="sr-only">{s.text}</span> : s.text}
    </span>
  );
}

export function repoStatusKey(repo) {
  if (!repo) return 'FAILED';
  if (repo.status === 'INDEXING') return repo.indexedAt ? 'SYNCING' : 'INDEXING';
  return repo.status;
}

export function Badge({ children, tone = 'neutral', title }) {
  return <span className={`badge badge-${tone}`} title={title}>{children}</span>;
}

export function EmptyState({ icon: Icon, title, children, actions }) {
  return (
    <div className="empty">
      {Icon && <span className="empty-icon"><Icon size={20} aria-hidden="true" /></span>}
      <h2>{title}</h2>
      {children && <div className="empty-body">{children}</div>}
      {actions && <div className="empty-actions">{actions}</div>}
    </div>
  );
}

export function Notice({ tone = 'info', title, children, action }) {
  const Icon = tone === 'err' ? XCircle : tone === 'warn' ? AlertTriangle : tone === 'ok' ? CheckCircle2 : Info;
  return (
    <div className={`notice notice-${tone}`} role={tone === 'err' ? 'alert' : 'note'}>
      <Icon size={16} aria-hidden="true" />
      <div className="notice-body">
        {title && <strong>{title}</strong>}
        {children && <div>{children}</div>}
      </div>
      {action}
    </div>
  );
}

export function Field({ label, hint, children }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

export function Tabs({ tabs, value, onChange, label }) {
  const refs = useRef([]);
  const onKey = (e, i) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    const n = (i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length;
    onChange(tabs[n].id);
    refs.current[n]?.focus();
  };
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t, i) => (
        <button key={t.id} ref={(el) => { refs.current[i] = el; }} type="button" role="tab" aria-selected={value === t.id}
          tabIndex={value === t.id ? 0 : -1} className={value === t.id ? 'active' : ''} onClick={() => onChange(t.id)}
          onKeyDown={(e) => onKey(e, i)}>
          {t.icon && <t.icon size={14} aria-hidden="true" />}{t.label}
          {t.count != null && <span className="tab-count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

// Long paths keep the file name visible; the directory part truncates.
export function FilePath({ path, lines, mono = true }) {
  const { dir, name } = splitPath(path);
  return (
    <span className={`filepath ${mono ? 'mono' : ''}`} title={path}>
      {dir && <span className="filepath-dir"><bdi>{dir}</bdi></span>}
      <span className="filepath-name">{name}</span>
      {lines && <span className="filepath-lines">{lines}</span>}
    </span>
  );
}

export function CopyButton({ text, label = 'Copy', iconOnly }) {
  const [done, setDone] = useState(false);
  const toast = useToast();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1200);
    } catch {
      toast.push({ tone: 'err', text: 'Clipboard is not available in this browser.' });
    }
  };
  if (iconOnly) return <IconButton icon={done ? Check : Copy} label={done ? 'Copied' : label} size={14} onClick={copy} />;
  return <Button size="sm" variant="ghost" icon={done ? Check : Copy} onClick={copy}>{done ? 'Copied' : label}</Button>;
}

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

export function KeyValue({ items }) {
  return (
    <dl className="kv">
      {items.filter((i) => i && i.value !== null && i.value !== undefined && i.value !== '').map((i) => (
        <div key={i.label} className="kv-row"><dt>{i.label}</dt><dd>{i.value}</dd></div>
      ))}
    </dl>
  );
}

// ------------------------------------------------------------------------------------------- toasts ---
const ToastCtx = createContext({ push: () => {} });
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const push = useCallback(({ tone = 'info', text, timeout = 4000 }) => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t.slice(-3), { id, tone, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), timeout);
  }, []);
  const value = useMemo(() => ({ push }), [push]);
  return (
    <ToastCtx.Provider value={value}>
      {children}
      <div className="toasts" aria-live="polite" role="status">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.tone}`}>
            {t.tone === 'err' ? <XCircle size={14} /> : t.tone === 'ok' ? <CheckCircle2 size={14} /> : <Info size={14} />}
            <span>{t.text}</span>
            <IconButton icon={X} size={12} label="Dismiss" tooltip={false} onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} />
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
