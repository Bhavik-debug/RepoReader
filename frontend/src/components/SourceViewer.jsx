import React, { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { api } from '../lib/api';
import { ErrorBanner, Spinner } from './common';

const CONTEXT_LINES = 15;

// Side panel showing the real source lines behind a citation (served by the backend from the indexed,
// redacted copy). The cited range is highlighted; surrounding lines give context.
export default function SourceViewer({ repoId, target, onClose, siblings = [], onNavigate }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [whole, setWhole] = useState(false);
  const panelRef = useRef(null);
  const hlRef = useRef(null);

  const { file_path: path, start_line: start, end_line: end } = target;
  useEffect(() => { setWhole(false); }, [path, start, end]);

  useEffect(() => {
    let cancelled = false;
    setData(null);
    setError(null);
    const qs = new URLSearchParams({ path });
    if (!whole && start) {
      qs.set('start', String(Math.max(1, start - CONTEXT_LINES)));
      qs.set('end', String((end || start) + CONTEXT_LINES));
    }
    api(`/api/repos/${repoId}/file?${qs}`)
      .then((d) => { if (!cancelled) setData(d); })
      .catch((e) => { if (!cancelled) setError(e.message); });
    return () => { cancelled = true; };
  }, [repoId, path, start, end, whole]);

  useEffect(() => { hlRef.current?.scrollIntoView({ block: 'center' }); }, [data]);
  useEffect(() => {
    panelRef.current?.focus();
    const onKey = (e) => {
      if (e.key === 'Escape') onClose();
      if (siblings.length > 1 && (e.key === 'ArrowRight' || e.key === 'ArrowLeft') && e.altKey) {
        const i = siblings.findIndex((s) => s.index === target.index);
        const next = siblings[(i + (e.key === 'ArrowRight' ? 1 : siblings.length - 1)) % siblings.length];
        onNavigate?.(next);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, siblings, target, onNavigate]);

  const idx = siblings.findIndex((s) => s.index === target.index);
  let firstHl = true;

  return (
    <aside className="drawer" role="dialog" aria-modal="false" aria-label={`Source ${path}`} tabIndex={-1} ref={panelRef}>
      <header className="drawer-head">
        <div className="drawer-title">
          <span className="mono">{path}</span>
          <span className="muted small">
            {start ? `lines ${start}–${end}` : 'file'}{target.symbol_name ? ` · ${target.symbol_type || 'symbol'} ${target.symbol_name}` : ''}
            {data ? ` · ${data.total_lines} lines total` : ''}
          </span>
        </div>
        <div className="drawer-actions">
          {siblings.length > 1 && idx >= 0 && (
            <>
              <button type="button" className="icon-btn" aria-label="Previous source (Alt+Left)" onClick={() => onNavigate(siblings[(idx + siblings.length - 1) % siblings.length])}><ChevronLeft size={16} /></button>
              <span className="muted small mono">S{target.index}</span>
              <button type="button" className="icon-btn" aria-label="Next source (Alt+Right)" onClick={() => onNavigate(siblings[(idx + 1) % siblings.length])}><ChevronRight size={16} /></button>
            </>
          )}
          {start && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setWhole((w) => !w)}>{whole ? 'Cited range' : 'Whole file'}</button>}
          <button type="button" className="icon-btn" aria-label="Close source viewer (Esc)" onClick={onClose}><X size={16} /></button>
        </div>
      </header>
      <div className="drawer-body">
        <ErrorBanner>{error}</ErrorBanner>
        {!data && !error && <Spinner label="Loading source…" />}
        {data && (
          <pre className="code" aria-label="Source code">
            {data.lines.map((line, i) => {
              const n = data.start + i;
              const hl = start && n >= start && n <= end;
              const ref = hl && firstHl ? hlRef : undefined;
              if (hl) firstHl = false;
              return (
                <div key={n} ref={ref} className={`code-line ${hl ? 'hl' : ''}`}>
                  <span className="ln" aria-hidden="true">{n}</span>
                  <code>{line || ' '}</code>
                </div>
              );
            })}
          </pre>
        )}
        {data && data.end < data.total_lines && !whole && <p className="muted small pad">Showing lines {data.start}–{data.end}.</p>}
      </div>
    </aside>
  );
}
