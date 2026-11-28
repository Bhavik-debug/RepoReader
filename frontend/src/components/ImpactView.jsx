import React, { useEffect, useRef, useState } from 'react';
import { Crosshair, Search } from 'lucide-react';
import { api } from '../lib/api';
import { EmptyState, ErrorBanner, Spinner } from './common';

const CONFIDENCE = {
  static: { label: 'static', title: 'Resolved from an import statement' },
  pattern: { label: 'route match', title: 'HTTP call whose URL matches a route pattern' },
  'name-match': { label: 'name match', title: 'Identifier appears in the file without a resolved import; may be a false positive' },
};

function Rows({ items, onOpen }) {
  if (!items.length) return <p className="muted small">None found.</p>;
  return (
    <table className="table">
      <thead><tr><th>File</th><th>Relationship</th><th>Evidence</th></tr></thead>
      <tbody>
        {items.map((d) => (
          <tr key={d.path + d.relationship}>
            <td className="mono small">{d.path}{d.is_test && <span className="tag">test</span>}</td>
            <td>{d.relationship} <span className={`tag conf-${d.confidence}`} title={CONFIDENCE[d.confidence]?.title}>{CONFIDENCE[d.confidence]?.label || d.confidence}</span></td>
            <td>
              {(d.evidence_lines || []).filter(Boolean).slice(0, 5).map((ln) => (
                <button key={ln} type="button" className="link mono small" onClick={() => onOpen({ file_path: d.path, start_line: ln, end_line: ln })}>L{ln}</button>
              ))}
              {!(d.evidence_lines || []).filter(Boolean).length && (
                <button type="button" className="link small" onClick={() => onOpen({ file_path: d.path, start_line: 1, end_line: 1 })}>open</button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function ImpactView({ repoId, initialTarget, onOpenSource }) {
  const [q, setQ] = useState('');
  const [options, setOptions] = useState([]);
  const [target, setTarget] = useState(initialTarget || null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef(null);

  useEffect(() => { if (initialTarget) setTarget(initialTarget); }, [initialTarget]);
  useEffect(() => {
    clearTimeout(timer.current);
    if (!q.trim()) { setOptions([]); return undefined; }
    timer.current = setTimeout(() => {
      api(`/api/repos/${repoId}/symbols?q=${encodeURIComponent(q.trim())}`).then((d) => setOptions(d.results)).catch(() => setOptions([]));
    }, 200);
    return () => clearTimeout(timer.current);
  }, [q, repoId]);

  useEffect(() => {
    if (!target) return;
    setBusy(true);
    setError(null);
    setResult(null);
    api(`/api/repos/${repoId}/impact`, { method: 'POST', body: { kind: target.kind, target: target.value, file: target.file } })
      .then(setResult).catch((e) => setError(e.message)).finally(() => setBusy(false));
  }, [target, repoId]);

  return (
    <section className="impact" aria-label="Impact analysis">
      <div className="impact-search">
        <label className="field grow">
          <span>What are you changing? Search for a function, class, route or file</span>
          <span className="input-icon">
            <Search size={14} aria-hidden="true" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. requireAuth, POST /api/login, models/User.js"
              role="combobox" aria-expanded={options.length > 0} aria-controls="impact-options" aria-autocomplete="list" />
          </span>
        </label>
        {options.length > 0 && (
          <ul id="impact-options" className="options" role="listbox">
            {options.slice(0, 12).map((o) => (
              <li key={`${o.kind}${o.value}${o.file}${o.line}`} role="option" aria-selected={false}>
                <button type="button" onClick={() => { setTarget(o); setQ(''); setOptions([]); }}>
                  <span className="tag">{o.kind === 'symbol' ? o.symbol_kind : o.kind}</span>
                  <span className="mono">{o.parent ? `${o.parent}.` : ''}{o.value}</span>
                  <span className="muted small mono">{o.file}:{o.line}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {!target && <EmptyState icon={<Crosshair size={28} />} title="Impact analysis">Pick a symbol, route or file to see which code depends on it, which API callers and tests are affected, and how confident each link is.</EmptyState>}
      {busy && <Spinner label="Analysing dependencies…" />}
      <ErrorBanner>{error}</ErrorBanner>
      {result && (
        <div className="impact-result">
          <h2 className="mono">{result.target.kind}: {result.target.value}</h2>
          {result.definition?.path && (
            <p className="small">Defined in <button type="button" className="link mono" onClick={() => onOpenSource({
              file_path: result.definition.path, start_line: result.definition.symbol?.start_line || result.definition.route?.start_line || 1,
              end_line: result.definition.symbol?.end_line || result.definition.route?.end_line || 1 })}>{result.definition.path}</button>
              {result.definition.other_definitions?.length > 0 && <span className="muted"> (also defined in {result.definition.other_definitions.join(', ')}; showing the first)</span>}
            </p>
          )}
          <div className="summary-row small">
            <span><strong>{result.summary.direct}</strong> directly dependent</span>
            <span><strong>{result.summary.inferred}</strong> possibly affected</span>
            <span><strong>{result.summary.routes}</strong> routes</span>
            <span><strong>{result.summary.tests}</strong> tests</span>
          </div>
          <h3>Directly dependent <span className="muted small">(static imports, matched API calls, same-file uses)</span></h3>
          <Rows items={result.direct} onOpen={onOpenSource} />
          <h3>Possibly affected <span className="muted small">(transitive importers, name matches: verify manually)</span></h3>
          <Rows items={result.inferred} onOpen={onOpenSource} />
          {result.routes.length > 0 && (<>
            <h3>Routes and their callers</h3>
            <ul className="plain">{result.routes.map((r) => (
              <li key={r.method + r.path}><span className="mono">{r.method} {r.path}</span> — {r.consumers.length ? r.consumers.map((c) => (
                <button key={c.path + c.line} type="button" className="link mono small" onClick={() => onOpenSource({ file_path: c.path, start_line: c.line, end_line: c.line })}>{c.path}:{c.line}</button>
              )) : <span className="muted small">no callers found in this repository</span>}</li>))}</ul>
          </>)}
          {result.models.length > 0 && (<><h3>Data models involved</h3><ul className="plain">{result.models.map((m) => <li key={m.name} className="mono small">{m.name} <span className="muted">({m.kind}{m.path ? ` · ${m.path}` : ''})</span></li>)}</ul></>)}
          <h3>Tests to run</h3>
          {result.tests.length ? <ul className="plain">{result.tests.map((t) => <li key={t} className="mono small">{t}</li>)}</ul> : <p className="muted small">No test files reference this target. That may mean it is untested, or tested indirectly.</p>}
          <details className="limits">
            <summary>Limitations of this analysis</summary>
            <ul>{result.limitations.map((l) => <li key={l} className="small">{l}</li>)}</ul>
          </details>
        </div>
      )}
    </section>
  );
}
