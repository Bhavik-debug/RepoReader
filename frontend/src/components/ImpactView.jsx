import React, { useEffect, useRef, useState } from 'react';
import { Crosshair, FlaskConical, Search } from 'lucide-react';
import { api } from '../lib/api';
import { groupImpact } from '../lib/insights';
import { Badge, EmptyState, FilePath, Notice, Spinner } from './ui';

const CONF = {
  static: { tone: 'ok', label: 'static import' },
  pattern: { tone: 'accent', label: 'route match' },
  'name-match': { tone: 'warn', label: 'name match' },
};

function Group({ g, onOpen }) {
  if (!g.items.length) return null;
  return (
    <section className="impact-group">
      <header><h3>{g.title} <span className="count">{g.items.length}</span></h3><p className="muted small">{g.hint}</p></header>
      <ul className="impact-list">
        {g.items.map((d) => (
          <li key={d.path + d.relationship}>
            <button type="button" className="impact-row" onClick={() => onOpen({ file_path: d.path, start_line: d.evidence_lines?.[0] || 1, end_line: d.evidence_lines?.[0] || 1 })}>
              <FilePath path={d.path} />
              {d.is_test && <Badge>test</Badge>}
              <span className="impact-rel">{d.relationship}</span>
              <Badge tone={CONF[d.confidence]?.tone}>{d.confidence === 'static' && /same file/.test(d.relationship) ? 'static (same file)' : CONF[d.confidence]?.label || d.confidence}</Badge>
              {d.evidence_lines?.filter(Boolean).length > 0 && <span className="mono muted small">L{d.evidence_lines.filter(Boolean).slice(0, 4).join(', L')}</span>}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function ImpactView({ repoId, initialTarget, onOpenSource }) {
  const [q, setQ] = useState('');
  const [options, setOptions] = useState([]);
  const [active, setActive] = useState(-1);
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
      api(`/api/repos/${repoId}/symbols?q=${encodeURIComponent(q.trim())}`).then((d) => { setOptions(d.results.slice(0, 12)); setActive(0); }).catch(() => setOptions([]));
    }, 180);
    return () => clearTimeout(timer.current);
  }, [q, repoId]);
  useEffect(() => {
    if (!target) return;
    setBusy(true); setError(null); setResult(null);
    api(`/api/repos/${repoId}/impact`, { method: 'POST', body: { kind: target.kind, target: target.value, file: target.file } })
      .then(setResult).catch((e) => setError(e.message)).finally(() => setBusy(false));
  }, [target, repoId]);

  const choose = (o) => { setTarget(o); setQ(''); setOptions([]); };
  const onKey = (e) => {
    if (!options.length) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => (a + 1) % options.length); }
    if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => (a + options.length - 1) % options.length); }
    if (e.key === 'Enter' && active >= 0) { e.preventDefault(); choose(options[active]); }
    if (e.key === 'Escape') setOptions([]);
  };
  const groups = result ? groupImpact(result) : null;
  const def = result?.definition;

  return (
    <section className="page" aria-labelledby="impact-title">
      <header className="page-head">
        <div>
          <h1 id="impact-title">Impact analysis</h1>
          <p className="muted">What might be affected if you change a function, class, route or file. Static analysis with stated confidence, not a guarantee.</p>
        </div>
      </header>
      <div className="combo">
        <label className="field">
          <span className="field-label">Target</span>
          <span className="input-icon">
            <Search size={14} aria-hidden="true" />
            <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder="Search a function, class, route (e.g. POST /api/login) or file"
              role="combobox" aria-expanded={options.length > 0} aria-controls="impact-options" aria-autocomplete="list"
              aria-activedescendant={active >= 0 && options.length ? `opt-${active}` : undefined} />
          </span>
        </label>
        {options.length > 0 && (
          <ul id="impact-options" className="options" role="listbox">
            {options.map((o, i) => (
              <li key={`${o.kind}${o.value}${o.file}${o.line}`} id={`opt-${i}`} role="option" aria-selected={i === active}
                className={i === active ? 'active' : ''} onMouseDown={(e) => { e.preventDefault(); choose(o); }}>
                <Badge>{o.kind === 'symbol' ? o.symbol_kind : o.kind}</Badge>
                <span className="mono truncate">{o.parent ? `${o.parent}.` : ''}{o.value}</span>
                <span className="muted small mono option-loc">{o.file}:{o.line}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {!target && <EmptyState icon={Crosshair} title="Pick something to change">Search above, or use <strong>Impact</strong> on any file in the Architecture view.</EmptyState>}
      {busy && <Spinner label="Analysing dependencies…" />}
      {error && <Notice tone="err" title="Analysis failed">{error}</Notice>}
      {result && groups && (
        <div className="impact-result">
          <div className="impact-target">
            <Badge>{result.target.kind}</Badge>
            <h2 className="mono">{result.target.value}</h2>
            {def?.path && (
              <button type="button" className="link" onClick={() => onOpenSource({ file_path: def.path,
                start_line: def.symbol?.start_line || def.route?.start_line || 1, end_line: def.symbol?.end_line || def.route?.end_line || 1 })}>
                defined in <FilePath path={def.path} />
              </button>
            )}
          </div>
          {def?.other_definitions?.length > 0 && <Notice tone="warn">Also defined in {def.other_definitions.join(', ')}; showing the first definition.</Notice>}
          <dl className="stats inline">
            <div><dt>static</dt><dd className="mono">{groups.static.items.length}</dd></div>
            <div><dt>route matches</dt><dd className="mono">{groups.route.items.length}</dd></div>
            <div><dt>name matches</dt><dd className="mono">{groups.name.items.length}</dd></div>
            <div><dt>inferred</dt><dd className="mono">{groups.inferred.items.length}</dd></div>
            <div><dt>tests</dt><dd className="mono">{result.tests.length}</dd></div>
          </dl>
          {Object.values(groups).every((g) => !g.items.length) && <p className="muted">Nothing in the indexed code references this target.</p>}
          {Object.entries(groups).map(([k, g]) => <Group key={k} g={g} onOpen={onOpenSource} />)}
          {result.routes.length > 0 && (
            <section className="impact-group">
              <header><h3>API routes in the target</h3></header>
              <ul className="impact-list">{result.routes.map((r) => (
                <li key={r.method + r.path} className="impact-row static-row">
                  <span className="mono"><span className="method">{r.method}</span> {r.path}</span>
                  <span className="muted small">{r.consumers.length ? `${r.consumers.length} caller(s)` : 'no callers found in this repository'}</span>
                </li>))}</ul>
            </section>
          )}
          <section className="impact-group">
            <header><h3><FlaskConical size={14} aria-hidden="true" /> Tests to run <span className="count">{result.tests.length}</span></h3></header>
            {result.tests.length ? <ul className="plain">{result.tests.map((t) => <li key={t}><FilePath path={t} /></li>)}</ul>
              : <p className="muted small">No test file references this target. It may be untested, or tested indirectly.</p>}
          </section>
          <details className="limits">
            <summary>Limitations of this analysis</summary>
            <ul>{result.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
          </details>
        </div>
      )}
    </section>
  );
}
