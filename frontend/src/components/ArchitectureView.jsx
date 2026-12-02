import React, { useEffect, useMemo, useState } from 'react';
import { Boxes, Crosshair, FileCode2, Maximize2, Minus, Plus, RefreshCw } from 'lucide-react';
import { api } from '../lib/api';
import { layoutModules } from '../lib/graphLayout';
import { number } from '../lib/format';
import { Badge, Button, EmptyState, FilePath, IconButton, Notice, Spinner, Tabs } from './ui';

const MAX_MODULES = 40;

function moduleRole(m) {
  if (m.entry_points.length) return 'entry';
  if (m.tests && m.tests === m.files) return 'test';
  if (m.routes) return 'api';
  return 'plain';
}

function ModuleGraph({ modules, edges, selected, onSelect }) {
  const layout = useMemo(() => layoutModules(modules, edges), [modules, edges]);
  const [hover, setHover] = useState(null);
  const [zoom, setZoom] = useState(1);
  const byName = useMemo(() => new Map(modules.map((m) => [m.name, m])), [modules]);
  const focus = selected || (hover?.type === 'node' ? hover.name : null);
  const near = useMemo(() => {
    if (!focus) return null;
    const s = new Set([focus]);
    edges.forEach((e) => { if (e.source === focus) s.add(e.target); if (e.target === focus) s.add(e.source); });
    return s;
  }, [focus, edges]);

  let detail = 'Hover a module or connection for details. Click a module to list its files.';
  if (hover?.type === 'edge') {
    detail = `${hover.e.source} → ${hover.e.target}: ${hover.e.weight} ${hover.e.kind === 'api' ? 'HTTP call(s) matched to routes' : 'static import(s)'}`;
  } else if (hover?.type === 'node') {
    const m = byName.get(hover.name);
    detail = `${m.name}: ${m.files} files · ${number(m.lines)} lines · ${m.languages.join(', ')}${m.routes ? ` · ${m.routes} routes` : ''}${m.models ? ` · ${m.models} models` : ''}${m.entry_points.length ? ` · entry: ${m.entry_points.join(', ')}` : ''}`;
  }

  return (
    <div className="graph">
      <div className="graph-toolbar">
        <div className="legend small">
          <span><i className="lg lg-import" /> import</span>
          <span><i className="lg lg-api" /> HTTP call → route</span>
          <span><i className="lg-node lg-entry" /> has entry point</span>
          <span><i className="lg-node lg-api-node" /> defines routes</span>
          <span><i className="lg-node lg-test" /> tests only</span>
        </div>
        <span className="zoom">
          <IconButton icon={Minus} label="Zoom out" size={14} onClick={() => setZoom((z) => Math.max(0.5, z - 0.15))} />
          <span className="mono small">{Math.round(zoom * 100)}%</span>
          <IconButton icon={Plus} label="Zoom in" size={14} onClick={() => setZoom((z) => Math.min(1.8, z + 0.15))} />
          <IconButton icon={Maximize2} label="Reset zoom" size={14} onClick={() => setZoom(1)} />
        </span>
      </div>
      <div className="graph-canvas">
        <svg width={layout.width * zoom} height={layout.height * zoom} viewBox={`0 0 ${layout.width} ${layout.height}`} role="img"
          aria-label={`Module dependency graph with ${modules.length} modules`}>
          <defs>
            <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M0,0 L8,4 L0,8 z" className="arrow-head" />
            </marker>
          </defs>
          {layout.links.map((l) => {
            const active = focus && (l.source === focus || l.target === focus);
            return (
              <g key={`${l.source}-${l.target}-${l.kind}`} className={`edge edge-${l.kind} ${focus && !active ? 'dim' : ''} ${active ? 'active' : ''}`}
                onMouseEnter={() => setHover({ type: 'edge', e: l })} onMouseLeave={() => setHover(null)}>
                <path d={l.path} className="edge-hit" />
                <path d={l.path} className="edge-line" markerEnd="url(#arrow)" strokeWidth={Math.min(1 + Math.log2(l.weight + 1) * 0.8, 3.5)} />
                {active && <text x={l.mx} y={l.my - 5} className="edge-label" textAnchor="middle">{l.weight}</text>}
              </g>
            );
          })}
          {layout.nodes.map((n) => {
            const m = byName.get(n.name);
            const label = n.name.length > 24 ? `${n.name.slice(0, 23)}…` : n.name;
            return (
              <g key={n.name} transform={`translate(${n.x},${n.y})`} role="button" tabIndex={0}
                className={`node role-${moduleRole(m)} ${selected === n.name ? 'selected' : ''} ${near && !near.has(n.name) ? 'dim' : ''}`}
                aria-pressed={selected === n.name} aria-label={`${n.name}: ${m.files} files`}
                onMouseEnter={() => setHover({ type: 'node', name: n.name })} onMouseLeave={() => setHover(null)}
                onFocus={() => setHover({ type: 'node', name: n.name })} onBlur={() => setHover(null)}
                onClick={() => onSelect(n.name)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(n.name); } }}>
                <title>{n.name}</title>
                <rect width={n.width} height={n.height} rx="5" />
                <text x="12" y="20" className="node-title">{label}</text>
                <text x="12" y="37" className="node-sub">{m.files} files{m.routes ? ` · ${m.routes} routes` : ''}{m.models ? ` · ${m.models} models` : ''}</text>
              </g>
            );
          })}
        </svg>
      </div>
      <div className="graph-detail small" aria-live="polite">{detail}</div>
    </div>
  );
}

function FileDetail({ file, onOpen, onSelectFile, onImpact, onBack, module }) {
  const top = file.symbols.filter((s) => !s.parent);
  return (
    <div className="inspector-body">
      <button type="button" className="link small" onClick={onBack}>← {module}</button>
      <div className="inspector-head">
        <FilePath path={file.path} />
        <div className="row">
          <Button size="sm" variant="ghost" icon={FileCode2} onClick={() => onOpen({ file_path: file.path, start_line: 1, end_line: 1 })}>Open</Button>
          <Button size="sm" variant="ghost" icon={Crosshair} onClick={() => onImpact({ kind: 'file', value: file.path })}>Impact</Button>
        </div>
      </div>
      <div className="chips">
        <Badge>{file.language}</Badge>
        <Badge>{file.line_count} lines</Badge>
        <Badge tone={file.parser === 'none' ? 'warn' : 'ok'} title={file.parser === 'none' ? 'No AST parser for this language; chunked by line windows' : file.parser}>
          {file.parser === 'none' ? 'not parsed' : 'AST parsed'}
        </Badge>
        {file.entry_point && <Badge tone="accent">entry: {file.entry_point}</Badge>}
        {file.is_test && <Badge>test</Badge>}
      </div>
      {file.routes.length > 0 && (<><h4>Routes</h4><ul className="plain">{file.routes.map((r) => (
        <li key={`${r.method}${r.path}${r.start_line}`}><button type="button" className="link mono" onClick={() => onOpen({ file_path: file.path, start_line: r.start_line, end_line: r.end_line })}><span className="method">{r.method}</span> {r.path}</button></li>))}</ul></>)}
      {top.length > 0 && (<><h4>Symbols ({top.length})</h4><ul className="plain cols">{top.slice(0, 80).map((s) => (
        <li key={`${s.name}${s.start_line}`}><button type="button" className="link mono" onClick={() => onOpen({ file_path: file.path, start_line: s.start_line, end_line: s.end_line, symbol_name: s.name, symbol_type: s.kind })}>{s.name}</button> <span className="muted small">{s.kind}</span></li>))}</ul></>)}
      <h4>Imports ({file.resolved_imports.length})</h4>
      {file.resolved_imports.length ? <ul className="plain">{file.resolved_imports.map((p) => <li key={p}><button type="button" className="link" onClick={() => onSelectFile(p)}><FilePath path={p} /></button></li>)}</ul> : <p className="muted small">No imports resolved to files in this repository.</p>}
      <h4>Imported by ({file.imported_by.length})</h4>
      {file.imported_by.length ? <ul className="plain">{file.imported_by.map((p) => <li key={p}><button type="button" className="link" onClick={() => onSelectFile(p)}><FilePath path={p} /></button></li>)}</ul> : <p className="muted small">No static importers found.</p>}
      {file.client_calls.length > 0 && (<><h4>Outgoing HTTP calls</h4><ul className="plain">{file.client_calls.map((c) => (
        <li key={`${c.method}${c.url}${c.line}`}><button type="button" className="link mono" onClick={() => onOpen({ file_path: file.path, start_line: c.line, end_line: c.line })}><span className="method">{c.method}</span> {c.url}</button></li>))}</ul></>)}
    </div>
  );
}

export default function ArchitectureView({ repoId, onOpenSource, onImpact, onSync }) {
  const [graph, setGraph] = useState(null);
  const [error, setError] = useState(null);
  const [missing, setMissing] = useState(false);
  const [module, setModule] = useState(null);
  const [filePath, setFilePath] = useState(null);
  const [tab, setTab] = useState('routes');

  useEffect(() => {
    let cancelled = false;
    setGraph(null); setModule(null); setFilePath(null); setError(null); setMissing(false);
    api(`/api/repos/${repoId}/architecture`)
      .then((d) => { if (!cancelled) setGraph(d.graph); })
      .catch((e) => { if (!cancelled) { if (e.status === 404) setMissing(true); else setError(e.message); } });
    return () => { cancelled = true; };
  }, [repoId]);

  const byPath = useMemo(() => new Map((graph?.files || []).map((f) => [f.path, f])), [graph]);
  const shownModules = useMemo(() => (graph?.modules || []).slice(0, MAX_MODULES), [graph]);
  if (error) return <div className="page"><Notice tone="err" title="Could not load the architecture">{error}</Notice></div>;
  if (missing || (graph && !graph.files?.length)) {
    return <div className="page"><EmptyState icon={Boxes} title="No structure data yet" actions={<Button variant="primary" icon={RefreshCw} onClick={onSync}>Sync repository</Button>}>This repository was indexed before structure extraction existed, or its index was removed.</EmptyState></div>;
  }
  if (!graph) return <div className="page"><Spinner label="Loading architecture…" /></div>;

  const routes = graph.files.flatMap((f) => f.routes.map((r) => ({ ...r, file: f.path })));
  const callers = (r) => graph.edges.filter((e) => e.kind === 'api' && e.target === r.file && e.detail.endsWith(`${r.method} ${r.path}`));
  const models = graph.files.flatMap((f) => f.models.map((m) => ({ ...m, file: f.path })));
  const entries = graph.files.filter((f) => f.entry_point);
  const files = module ? graph.files.filter((f) => f.module === module).sort((a, b) => b.line_count - a.line_count) : [];
  const file = filePath ? byPath.get(filePath) : null;
  const selectFile = (p) => { const f = byPath.get(p); if (f) { setModule(f.module); setFilePath(p); } };
  const shown = new Set(shownModules.map((m) => m.name));

  return (
    <section className="page page-wide" aria-labelledby="arch-title">
      <header className="page-head">
        <div>
          <h1 id="arch-title">Architecture</h1>
          <p className="muted">Built from parsed imports, route definitions and HTTP calls. No relationships are generated by an AI model.</p>
        </div>
        <dl className="stats">
          {[['files', graph.stats.files], ['AST parsed', graph.stats.parsed_files], ['symbols', graph.stats.symbols], ['routes', graph.stats.routes], ['models', graph.stats.models], ['test files', graph.stats.tests]].map(([k, v]) => (
            <div key={k}><dt>{k}</dt><dd className="mono">{number(v)}</dd></div>
          ))}
        </dl>
      </header>
      {graph.modules.length > MAX_MODULES && <Notice tone="info">Showing the {MAX_MODULES} largest of {graph.modules.length} modules.</Notice>}
      <div className="arch-main">
        <ModuleGraph modules={shownModules} edges={graph.module_edges.filter((e) => shown.has(e.source) && shown.has(e.target))}
          selected={module} onSelect={(m) => { setModule(m === module ? null : m); setFilePath(null); }} />
        <aside className="inspector" aria-label="Inspector">
          {!module && <EmptyState title="Select a module">Click a module in the graph to list its files, symbols, routes and dependencies.</EmptyState>}
          {module && !file && (
            <div className="inspector-body">
              <div className="inspector-head"><h3 className="mono">{module}</h3><span className="muted small">{files.length} files</span></div>
              <ul className="file-list">
                {files.map((f) => (
                  <li key={f.path}>
                    <button type="button" className="file-row" onClick={() => setFilePath(f.path)}>
                      <FilePath path={module === '(root)' ? f.path : f.path.slice(module.length + 1)} />
                      <span className="muted small">{f.line_count} lines{f.routes.length ? ` · ${f.routes.length} routes` : ''}{f.entry_point ? ' · entry' : ''}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {file && <FileDetail file={file} module={module} onBack={() => setFilePath(null)} onOpen={onOpenSource} onSelectFile={selectFile} onImpact={onImpact} />}
        </aside>
      </div>

      <Tabs label="Repository facts" value={tab} onChange={setTab} tabs={[
        { id: 'routes', label: 'API routes', count: routes.length },
        { id: 'models', label: 'Data models', count: models.length },
        { id: 'entries', label: 'Entry points', count: entries.length },
      ]} />
      <div className="tab-panel" role="tabpanel">
        {tab === 'routes' && (routes.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Route</th><th>Defined in</th><th>Callers found in this repo</th></tr></thead>
              <tbody>{routes.map((r) => (
                <tr key={`${r.file}${r.method}${r.path}${r.start_line}`}>
                  <td><button type="button" className="link mono" onClick={() => onOpenSource({ file_path: r.file, start_line: r.start_line, end_line: r.end_line })}><span className="method">{r.method}</span> {r.path}</button></td>
                  <td><button type="button" className="link" onClick={() => selectFile(r.file)}><FilePath path={r.file} lines={`L${r.start_line}`} /></button></td>
                  <td>{callers(r).length ? callers(r).map((c) => (
                    <button key={c.source + c.line} type="button" className="link block" onClick={() => onOpenSource({ file_path: c.source, start_line: c.line, end_line: c.line })}><FilePath path={c.source} lines={`L${c.line}`} /></button>
                  )) : <span className="muted">none found</span>}</td>
                </tr>))}</tbody>
            </table>
          </div>
        ) : <p className="muted">No HTTP routes detected (Express-style and FastAPI/Flask decorators are recognised).</p>)}
        {tab === 'models' && (models.length ? (
          <ul className="plain">{models.map((m) => <li key={`${m.file}${m.name}`}><button type="button" className="link mono" onClick={() => onOpenSource({ file_path: m.file, start_line: m.start_line, end_line: m.end_line })}>{m.name}</button> <span className="muted small">{m.kind} · {m.file}</span></li>)}</ul>
        ) : <p className="muted">No data models detected (Mongoose models/schemas, Pydantic and ORM classes are recognised).</p>)}
        {tab === 'entries' && (entries.length ? (
          <ul className="plain">{entries.map((f) => <li key={f.path}><button type="button" className="link" onClick={() => selectFile(f.path)}><FilePath path={f.path} /></button> <span className="muted small">{f.entry_point}</span></li>)}</ul>
        ) : <p className="muted">No entry points detected.</p>)}
      </div>
    </section>
  );
}
