import React, { useEffect, useMemo, useState } from 'react';
import { Boxes, Crosshair, FileCode2 } from 'lucide-react';
import { api } from '../lib/api';
import { layoutModules } from '../lib/graphLayout';
import { EmptyState, ErrorBanner, Spinner } from './common';

function Stat({ label, value }) {
  return <div className="stat"><span className="stat-value">{value}</span><span className="stat-label">{label}</span></div>;
}

function ModuleGraph({ modules, edges, selected, onSelect }) {
  const layout = useMemo(() => layoutModules(modules, edges), [modules, edges]);
  const focusSet = useMemo(() => {
    if (!selected) return null;
    const s = new Set([selected]);
    edges.forEach((e) => { if (e.source === selected) s.add(e.target); if (e.target === selected) s.add(e.source); });
    return s;
  }, [selected, edges]);
  return (
    <div className="graph-wrap">
      <svg width={layout.width} height={layout.height} role="img" aria-label="Module dependency graph">
        <defs>
          <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L8,4 L0,8 z" className="arrow-head" />
          </marker>
        </defs>
        {layout.links.map((l) => {
          const dim = focusSet && !(l.source === selected || l.target === selected);
          return (
            <path key={`${l.source}-${l.target}-${l.kind}`} d={l.path} markerEnd="url(#arrow)"
              className={`edge edge-${l.kind} ${dim ? 'dim' : ''}`} strokeWidth={Math.min(1 + Math.log2(l.weight + 1), 4)}>
              <title>{`${l.source} → ${l.target}: ${l.weight} ${l.kind === 'api' ? 'HTTP call(s)' : 'import(s)'}`}</title>
            </path>
          );
        })}
        {layout.nodes.map((n) => {
          const m = modules.find((x) => x.name === n.name);
          const dim = focusSet && !focusSet.has(n.name);
          return (
            <g key={n.name} transform={`translate(${n.x},${n.y})`} className={`node ${selected === n.name ? 'selected' : ''} ${dim ? 'dim' : ''}`}
              role="button" tabIndex={0} aria-pressed={selected === n.name} aria-label={`Module ${n.name}, ${m.files} files`}
              onClick={() => onSelect(n.name)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(n.name); } }}>
              <rect width={n.width} height={n.height} rx="6" />
              <text x="10" y="18" className="node-title">{n.name.length > 22 ? `${n.name.slice(0, 21)}…` : n.name}</text>
              <text x="10" y="34" className="node-sub">
                {m.files} files{m.routes ? ` · ${m.routes} routes` : ''}{m.models ? ` · ${m.models} models` : ''}{m.entry_points.length ? ' · entry' : ''}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="legend small muted">
        <span><i className="lg lg-import" /> import (static)</span>
        <span><i className="lg lg-api" /> HTTP call matched to a route (pattern)</span>
        <span>Arrows point from the dependent module to its dependency.</span>
      </div>
    </div>
  );
}

function FileDetail({ file, byPath, onOpen, onSelectFile, onImpact }) {
  const top = file.symbols.filter((s) => !s.parent);
  return (
    <div className="detail">
      <div className="detail-head">
        <h3 className="mono">{file.path}</h3>
        <div className="row gap-sm">
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onOpen({ file_path: file.path, start_line: 1, end_line: Math.min(file.line_count, 40) })}><FileCode2 size={12} /> Open</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onImpact({ kind: 'file', value: file.path })}><Crosshair size={12} /> Impact</button>
        </div>
      </div>
      <p className="muted small">{file.language} · {file.line_count} lines · {file.parser === 'none' ? 'not parsed (line-window chunks)' : `parsed with ${file.parser}`}{file.entry_point ? ` · entry point (${file.entry_point})` : ''}{file.is_test ? ' · test' : ''}</p>
      {file.routes.length > 0 && (<><h4>Routes</h4><ul className="plain">{file.routes.map((r) => (
        <li key={`${r.method}${r.path}`}><button type="button" className="link mono" onClick={() => onOpen({ file_path: file.path, start_line: r.start_line, end_line: r.end_line })}>{r.method} {r.path}</button></li>))}</ul></>)}
      {top.length > 0 && (<><h4>Symbols</h4><ul className="plain cols">{top.slice(0, 60).map((s) => (
        <li key={`${s.name}${s.start_line}`}><button type="button" className="link mono" onClick={() => onOpen({ file_path: file.path, start_line: s.start_line, end_line: s.end_line, symbol_name: s.name, symbol_type: s.kind })}>{s.name}</button> <span className="muted small">{s.kind}</span></li>))}</ul></>)}
      <h4>Imports ({file.resolved_imports.length} in repo)</h4>
      {file.resolved_imports.length ? <ul className="plain">{file.resolved_imports.map((p) => <li key={p}><button type="button" className="link mono" onClick={() => onSelectFile(p)}>{p}</button></li>)}</ul> : <p className="muted small">None resolved to repository files.</p>}
      <h4>Imported by ({file.imported_by.length})</h4>
      {file.imported_by.length ? <ul className="plain">{file.imported_by.map((p) => <li key={p}><button type="button" className="link mono" onClick={() => onSelectFile(p)}>{p}</button></li>)}</ul> : <p className="muted small">No static importers found.</p>}
      {file.client_calls.length > 0 && (<><h4>Outgoing HTTP calls</h4><ul className="plain">{file.client_calls.map((c) => (
        <li key={`${c.method}${c.url}${c.line}`}><button type="button" className="link mono" onClick={() => onOpen({ file_path: file.path, start_line: c.line, end_line: c.line })}>{c.method} {c.url}</button></li>))}</ul></>)}
      {!byPath && null}
    </div>
  );
}

export default function ArchitectureView({ repoId, onOpenSource, onImpact }) {
  const [graph, setGraph] = useState(null);
  const [error, setError] = useState(null);
  const [module, setModule] = useState(null);
  const [filePath, setFilePath] = useState(null);

  const load = () => {
    setError(null);
    api(`/api/repos/${repoId}/architecture`).then((d) => setGraph(d.graph)).catch((e) => setError(e.message));
  };
  useEffect(() => { setGraph(null); setModule(null); setFilePath(null); load(); }, [repoId]); // eslint-disable-line react-hooks/exhaustive-deps

  const byPath = useMemo(() => new Map((graph?.files || []).map((f) => [f.path, f])), [graph]);
  if (error) return <div className="pad"><ErrorBanner onRetry={load}>{error}</ErrorBanner></div>;
  if (!graph) return <EmptyState title="Loading architecture…"><Spinner /></EmptyState>;
  if (!graph.files?.length) return <EmptyState icon={<Boxes size={28} />} title="No structure data">Re-index the repository to build the architecture map.</EmptyState>;

  const files = module ? graph.files.filter((f) => f.module === module) : [];
  const file = filePath ? byPath.get(filePath) : null;
  const routes = graph.files.flatMap((f) => f.routes.map((r) => ({ ...r, file: f.path })));
  const consumers = (r) => graph.edges.filter((e) => e.kind === 'api' && e.target === r.file && e.detail.endsWith(`${r.method} ${r.path}`));
  const models = graph.files.flatMap((f) => f.models.map((m) => ({ ...m, file: f.path })));
  const entries = graph.files.filter((f) => f.entry_point);
  const selectFile = (p) => { const f = byPath.get(p); if (f) { setModule(f.module); setFilePath(p); } };

  return (
    <section className="arch" aria-label="Architecture">
      <div className="stats">
        <Stat label="files indexed" value={graph.stats.files} />
        <Stat label="parsed with AST" value={graph.stats.parsed_files} />
        <Stat label="symbols" value={graph.stats.symbols} />
        <Stat label="routes" value={graph.stats.routes} />
        <Stat label="models" value={graph.stats.models} />
        <Stat label="test files" value={graph.stats.tests} />
      </div>
      <p className="muted small">Built from parsed imports, route definitions and HTTP calls in the indexed code. No AI-generated relationships.</p>
      <div className="arch-main">
        <ModuleGraph modules={graph.modules} edges={graph.module_edges} selected={module}
          onSelect={(m) => { setModule(m === module ? null : m); setFilePath(null); }} />
        <div className="inspector">
          {!module && <p className="muted pad">Select a module to list its files.</p>}
          {module && !file && (
            <div className="detail">
              <h3 className="mono">{module}</h3>
              <ul className="plain">
                {files.sort((a, b) => b.line_count - a.line_count).map((f) => (
                  <li key={f.path}>
                    <button type="button" className="link mono" onClick={() => setFilePath(f.path)}>{f.path.slice(module === '(root)' ? 0 : module.length + 1)}</button>
                    <span className="muted small"> {f.line_count} lines{f.routes.length ? ` · ${f.routes.length} routes` : ''}{f.entry_point ? ' · entry' : ''}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {file && (
            <>
              <button type="button" className="link small pad" onClick={() => setFilePath(null)}>← {module}</button>
              <FileDetail file={file} byPath={byPath} onOpen={onOpenSource} onSelectFile={selectFile} onImpact={onImpact} />
            </>
          )}
        </div>
      </div>

      <div className="tables">
        <div>
          <h3>Entry points</h3>
          {entries.length ? <ul className="plain">{entries.map((f) => <li key={f.path}><button type="button" className="link mono" onClick={() => selectFile(f.path)}>{f.path}</button> <span className="muted small">{f.entry_point}</span></li>)}</ul> : <p className="muted small">None detected.</p>}
          <h3>Data models</h3>
          {models.length ? <ul className="plain">{models.map((m) => <li key={`${m.file}${m.name}`}><button type="button" className="link mono" onClick={() => onOpenSource({ file_path: m.file, start_line: m.start_line, end_line: m.end_line })}>{m.name}</button> <span className="muted small">{m.kind} · {m.file}</span></li>)}</ul> : <p className="muted small">None detected.</p>}
        </div>
        <div>
          <h3>API routes ({routes.length})</h3>
          {routes.length ? (
            <table className="table">
              <thead><tr><th>Route</th><th>Defined in</th><th>Callers found</th></tr></thead>
              <tbody>
                {routes.map((r) => (
                  <tr key={`${r.file}${r.method}${r.path}`}>
                    <td><button type="button" className="link mono" onClick={() => onOpenSource({ file_path: r.file, start_line: r.start_line, end_line: r.end_line })}>{r.method} {r.path}</button></td>
                    <td className="mono small">{r.file}:{r.start_line}</td>
                    <td>{consumers(r).map((c) => <span key={c.source + c.line} className="mono small block">{c.source}:{c.line}</span>)}{!consumers(r).length && <span className="muted small">—</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className="muted small">No HTTP routes detected.</p>}
        </div>
      </div>
    </section>
  );
}
