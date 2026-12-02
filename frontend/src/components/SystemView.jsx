import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Server } from 'lucide-react';
import { api } from '../lib/api';
import { Badge, Button, EmptyState, KeyValue, Notice, Spinner } from './ui';

function Provider({ title, p, reach }) {
  if (!p) return null;
  return (
    <div className="panel">
      <h2 className="panel-title">{title}</h2>
      <KeyValue items={[
        { label: 'Model', value: <span className="mono">{p.model}</span> },
        { label: 'Provider', value: p.provider || (p.hosted ? 'Hosted API' : 'Local') },
        { label: 'Endpoint', value: p.base_url && <span className="mono">{p.base_url}</span> },
        { label: 'Runs', value: p.hosted ? <Badge tone="warn">hosted: data leaves this machine</Badge> : <Badge tone="ok">locally</Badge> },
        { label: 'API key', value: p.key_configured == null ? null : p.key_configured ? 'configured' : <Badge tone="err">missing</Badge> },
        { label: 'Reachable', value: reach ? (reach.reachable ? `yes (${reach.latency_ms} ms)` : <Badge tone="err">no ({reach.error})</Badge>) : null },
      ]} />
    </div>
  );
}

// Read-only view of the engine's provider configuration (the engine never returns keys).
export default function SystemView() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [probing, setProbing] = useState(false);
  const load = useCallback(async (probe = false) => {
    setError(null);
    setProbing(probe);
    try {
      setData(await api(`/api/system/status${probe ? '?probe=1' : ''}`));
    } catch (e) {
      setError(e.message);
    } finally {
      setProbing(false);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  if (error) return <div className="page"><Notice tone="err" title="Could not load system status">{error}</Notice></div>;
  if (!data) return <div className="page"><Spinner label="Loading system status…" /></div>;
  if (!data.engine.reachable) {
    return <div className="page"><EmptyState icon={Server} title="AI engine unreachable">Start it with <code>npm run dev</code> and refresh.</EmptyState></div>;
  }
  const p = data.providers;
  const r = data.reachability || {};
  return (
    <section className="page" aria-labelledby="sys-title">
      <header className="page-head">
        <div>
          <h1 id="sys-title">System status</h1>
          <p className="muted">Model providers and services used by this installation. Configured in the server's <code>.env</code>.</p>
        </div>
        <div className="page-actions">
          <Button icon={RefreshCw} loading={probing} onClick={() => load(true)}>Check reachability</Button>
        </div>
      </header>
      <Notice tone={p.allow_hosted_inference ? 'warn' : 'ok'} title="Privacy">{data.privacy}</Notice>
      {Object.keys(data.errors || {}).length > 0 && (
        <Notice tone="err" title="Provider errors">{Object.entries(data.errors).map(([k, v]) => <div key={k}><strong>{k}:</strong> {v}</div>)}</Notice>
      )}
      <div className="overview-grid">
        <Provider title="Answer generation" p={p.llm} reach={r.llm} />
        <Provider title="Fallback model" p={p.llm_fallback} />
        <Provider title="Embeddings" p={{ ...p.embedding, provider: p.embedding.provider }} reach={r.embedding} />
        <Provider title="Reranking" p={{ ...p.rerank, provider: p.rerank.provider }} reach={r.rerank} />
        <div className="panel">
          <h2 className="panel-title">Services</h2>
          <KeyValue items={[
            { label: 'Engine', value: data.engine.status },
            { label: 'Vector database', value: data.engine.qdrant },
            { label: 'MongoDB', value: data.mongo ? 'connected' : <Badge tone="err">disconnected</Badge> },
            { label: 'Context budget', value: `${p.retrieval.top_k} chunks · ${p.retrieval.context_max_chars.toLocaleString()} chars` },
            { label: 'Rerank candidates', value: p.retrieval.rerank_candidates },
          ]} />
        </div>
      </div>
    </section>
  );
}
