import React from 'react';
import { Boxes, Crosshair, ExternalLink, MessageSquare, RefreshCw, RotateCcw, Trash2 } from 'lucide-react';
import { Button, IconButton, KeyValue, Notice, StatusPill, repoStatusKey } from './ui';
import IndexProgress from './IndexProgress';
import { duration, number, relativeTime } from '../lib/format';
import { repoHealth } from '../lib/insights';

const SUGGESTED = [
  'What does this project do, and where is its entry point?',
  'Where is authentication or authorization implemented?',
  'How does data flow from an incoming request to storage?',
];

const STAGE_LABELS = {
  download: 'Download', extract: 'Extract', discover: 'Scan', read: 'Read', redact: 'Redact', parse: 'Parse',
  chunk: 'Chunk', stage_sources: 'Store sources', embed_reuse: 'Vector reuse', embed: 'Embed', vector_upsert: 'Vector upsert',
  vector_delete: 'Vector cleanup', catalog: 'Catalog', graph: 'Graph', manifest: 'Manifest', finalize: 'Finalize',
};

function StageTimings({ stages }) {
  const rows = Object.entries(stages || {}).filter(([, s]) => s >= 0.01);
  if (!rows.length) return null;
  const max = Math.max(...rows.map(([, s]) => s));
  return (
    <div className="timings">
      <h3>Last run by stage</h3>
      <ul>
        {rows.map(([k, s]) => (
          <li key={k}>
            <span className="timing-label">{STAGE_LABELS[k] || k}</span>
            <span className="timing-bar"><span style={{ width: `${Math.max(2, (100 * s) / max)}%` }} /></span>
            <span className="timing-value mono">{duration(s)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function OverviewView({ repo, indexStatus, onNavigate, onSync, onDelete, onAsk, busy }) {
  const health = repoHealth(repo, indexStatus);
  const s = repo.indexStats || {};
  const skipped = s.skipped ? Object.entries(s.skipped).map(([k, v]) => `${v} ${k.replace(/_/g, ' ')}`).join(', ') : null;
  const lastRun = s.mode === 'incremental'
    ? `${s.added ?? 0} added · ${s.changed ?? 0} changed · ${s.removed ?? 0} removed · ${s.unchanged ?? 0} unchanged`
    : s.mode === 'full' ? 'Full index' : null;
  const queryable = repo.status === 'READY' || Boolean(repo.indexedAt);

  return (
    <section className="page" aria-labelledby="overview-title">
      <header className="page-head">
        <div className="page-title">
          <h1 id="overview-title"><span className="muted">{repo.owner} /</span> {repo.name}</h1>
          <div className="meta-row">
            <StatusPill status={health.kind === 'needs_sync' ? 'NEEDS_SYNC' : repoStatusKey(repo)} />
            <a className="link muted" href={repo.repoUrl} target="_blank" rel="noreferrer noopener">
              github.com/{repo.owner}/{repo.name}<ExternalLink size={12} aria-hidden="true" />
            </a>
            <span className="muted">{repo.ref ? `branch ${repo.ref}` : 'default branch'}</span>
          </div>
        </div>
        <div className="page-actions">
          <Button variant="primary" icon={MessageSquare} disabled={!queryable} onClick={() => onNavigate('ask')}>Ask</Button>
          <Button icon={Boxes} disabled={!queryable} onClick={() => onNavigate('architecture')}>Architecture</Button>
          <Button icon={RefreshCw} disabled={repo.status === 'INDEXING'} loading={busy} onClick={() => onSync()}>Sync</Button>
          <IconButton icon={Trash2} label="Delete repository" onClick={onDelete} />
        </div>
      </header>

      {health.kind === 'indexing' && (
        <div className="panel">
          <h2 className="panel-title">Indexing</h2>
          <IndexProgress progress={repo.progress} />
          <p className="muted small">You can leave this page; indexing continues in the background.</p>
        </div>
      )}
      {health.kind === 'syncing' && (
        <div className="panel">
          <Notice tone="info" title="Syncing with the latest commit">
            Only changed files are re-processed. The previous index stays available meanwhile, so you can keep asking questions.
          </Notice>
          <IndexProgress progress={repo.progress} compact />
        </div>
      )}
      {health.kind === 'failed' && (
        <Notice tone="err" title="Indexing failed" action={<Button icon={RotateCcw} onClick={() => onSync()}>Retry</Button>}>
          {repo.errorMessage || 'The AI engine reported an error.'}
        </Notice>
      )}
      {health.kind === 'sync_failed' && (
        <Notice tone="err" title="Last sync failed. The previous index is still in use." action={<Button icon={RotateCcw} onClick={() => onSync()}>Retry sync</Button>}>
          {repo.errorMessage}
        </Notice>
      )}
      {health.kind === 'needs_sync' && (
        <Notice tone="warn" title="This repository needs a sync" action={<Button variant="primary" icon={RefreshCw} onClick={() => onSync()}>Sync now</Button>}>
          {health.reason}
        </Notice>
      )}

      <div className="overview-grid">
        <div className="panel">
          <h2 className="panel-title">Index</h2>
          <KeyValue items={[
            { label: 'Last indexed', value: repo.indexedAt ? <span title={new Date(repo.indexedAt).toLocaleString()}>{relativeTime(repo.indexedAt)}</span> : 'Never' },
            { label: 'Files indexed', value: number(repo.fileCount) },
            { label: 'Chunks', value: number(repo.chunkCount) },
            { label: 'Last run', value: lastRun },
            { label: 'Duration', value: duration(s.durationS) },
            { label: 'Chunks embedded', value: s.chunksEmbedded != null ? `${number(s.chunksEmbedded)}${s.chunksVectorReused ? ` (+${number(s.chunksVectorReused)} vectors reused)` : ''}` : null },
            { label: 'Embedding model', value: s.embeddingModel && <span className="mono">{s.embeddingModel}</span> },
            { label: 'Secrets redacted', value: s.redactions != null ? number(s.redactions) : null },
            { label: 'Skipped files', value: skipped },
            { label: 'Not embedded', value: s.chunksWithoutVector ? `${s.chunksWithoutVector} chunks rejected by the provider (keyword search only)` : null },
            { label: 'Failed files', value: s.filesFailed ? `${s.filesFailed} (indexed with fallback chunking)` : null },
          ]} />
        </div>
        <div className="panel">
          {s.stagesS ? <StageTimings stages={s.stagesS} /> : (
            <p className="muted small">Stage timings appear after the next sync.</p>
          )}
        </div>
      </div>

      {queryable && (
        <div className="panel">
          <h2 className="panel-title">Start exploring</h2>
          <div className="quick">
            {SUGGESTED.map((q) => (
              <button key={q} type="button" className="quick-item" onClick={() => onAsk(q)}>
                <MessageSquare size={14} aria-hidden="true" /><span>{q}</span>
              </button>
            ))}
            <button type="button" className="quick-item" onClick={() => onNavigate('impact')}>
              <Crosshair size={14} aria-hidden="true" /><span>What is affected if I change a function, route or file?</span>
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
