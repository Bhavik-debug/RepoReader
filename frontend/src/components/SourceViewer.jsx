import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Crosshair, X } from 'lucide-react';
import { api } from '../lib/api';
import { highlightLines } from '../lib/highlight';
import { languageLabel, lineRange, splitPath } from '../lib/format';
import { Badge, Button, CopyButton, IconButton, Notice, Spinner } from './ui';

const CONTEXT_LINES = 30;

// IDE-style source panel. Lines come from the backend's stored (redacted) copy of indexed files only.
export default function SourceViewer({ repoId, target, siblings = [], onNavigate, onClose }) {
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

  const jump = () => hlRef.current?.scrollIntoView({ block: 'center' });
  useEffect(() => { jump(); }, [data]);
  useEffect(() => {
    panelRef.current?.focus();
    const onKey = (e) => {
      if (e.key === 'Escape') onClose();
      if (siblings.length > 1 && e.altKey && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
        const i = siblings.findIndex((s) => s.index === target.index);
        onNavigate?.(siblings[(i + (e.key === 'ArrowRight' ? 1 : siblings.length - 1)) % siblings.length]);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, siblings, target, onNavigate]);

  const tokens = useMemo(() => (data ? highlightLines(data.lines, data.language) : []), [data]);
  const cited = data && start ? data.lines.slice(Math.max(0, start - data.start), Math.max(0, end - data.start + 1)).join('\n') : '';
  const idx = siblings.findIndex((s) => s.index === target.index);
  const { parts } = splitPath(path);
  let firstHl = true;

  return (
    <aside className="source-panel" role="complementary" aria-label={`Source: ${path}`} tabIndex={-1} ref={panelRef}>
      <header className="source-head">
        <div className="source-title">
          <nav className="breadcrumb mono" aria-label="File path">
            {parts.map((p, i) => (
              // eslint-disable-next-line react/no-array-index-key
              <span key={i} className={i === parts.length - 1 ? 'crumb-file' : 'crumb'}>{p}</span>
            ))}
          </nav>
          <div className="source-meta">
            {data?.language && <Badge>{languageLabel(data.language)}</Badge>}
            {start && <span className="mono">{lineRange(start, end)}</span>}
            {target.symbol_name && <span className="mono muted">{target.symbol_type ? `${target.symbol_type} ` : ''}{target.symbol_name}</span>}
            {data && <span className="muted">{data.total_lines} lines</span>}
          </div>
        </div>
        <div className="source-actions">
          {siblings.length > 1 && idx >= 0 && (
            <span className="pager">
              <IconButton icon={ChevronLeft} label="Previous source (Alt+←)" onClick={() => onNavigate(siblings[(idx + siblings.length - 1) % siblings.length])} />
              <span className="mono small">{idx + 1}/{siblings.length}</span>
              <IconButton icon={ChevronRight} label="Next source (Alt+→)" onClick={() => onNavigate(siblings[(idx + 1) % siblings.length])} />
            </span>
          )}
          <IconButton icon={X} label="Close (Esc)" onClick={onClose} />
        </div>
      </header>
      <div className="source-toolbar">
        {start && <Button size="sm" variant="ghost" icon={Crosshair} onClick={jump}>Cited lines</Button>}
        {start && <Button size="sm" variant="ghost" onClick={() => setWhole((w) => !w)}>{whole ? 'Show context only' : 'Whole file'}</Button>}
        <span className="spacer" />
        <CopyButton text={path} label="Copy path" />
        {cited && <CopyButton text={cited} label="Copy lines" />}
      </div>
      <div className="source-body">
        {error && <div className="pad"><Notice tone="err" title="Could not open this file">{error}</Notice></div>}
        {!data && !error && <div className="pad"><Spinner label="Loading source…" /></div>}
        {data && (
          <pre className="code" aria-label="Source code">
            {tokens.map((line, i) => {
              const n = data.start + i;
              const hl = start && n >= start && n <= end;
              const ref = hl && firstHl ? hlRef : undefined;
              if (hl) firstHl = false;
              return (
                <div key={n} ref={ref} className={`code-line ${hl ? 'hl' : ''}`}>
                  <span className="ln" aria-hidden="true">{n}</span>
                  <code>{line.map(([t, s], j) => (t ? <span key={j} className={`tk-${t}`}>{s}</span> : s))}{line.length === 1 && !line[0][1] ? ' ' : ''}</code>
                </div>
              );
            })}
          </pre>
        )}
        {data && (data.start > 1 || data.end < data.total_lines) && !whole && (
          <p className="muted small pad">Showing lines {data.start}–{data.end} of {data.total_lines}. <button type="button" className="link" onClick={() => setWhole(true)}>Show whole file</button></p>
        )}
      </div>
    </aside>
  );
}
