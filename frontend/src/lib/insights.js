// View-model helpers for indexing progress, repository health and impact grouping (pure, unit-tested).

export const INDEX_STAGES = [
  { id: 'queued', label: 'Queued' },
  { id: 'downloading', label: 'Download' },
  { id: 'extracting', label: 'Extract' },
  { id: 'scanning', label: 'Scan & filter' },
  { id: 'parsing', label: 'Parse & chunk' },
  { id: 'embedding', label: 'Embed' },
  { id: 'storing', label: 'Store' },
  { id: 'done', label: 'Ready' },
];

// Stage list with state for the progress stepper. Percent only when the engine reports a real total.
export function progressModel(progress) {
  const phase = progress?.phase || 'queued';
  const idx = Math.max(0, INDEX_STAGES.findIndex((s) => s.id === phase));
  const stages = INDEX_STAGES.map((s, i) => ({ ...s, state: i < idx ? 'done' : i === idx ? 'active' : 'todo' }));
  const total = progress?.total || 0;
  const percent = phase === 'embedding' && total > 0 ? Math.min(100, Math.round((100 * (progress.done || 0)) / total)) : null;
  return {
    stages,
    current: INDEX_STAGES[idx],
    percent,
    counts: total > 0 ? `${progress.done || 0} / ${total}` : null,
    elapsedS: progress?.elapsedS ?? null,
    etaS: percent !== null && percent < 100 ? (progress?.etaS ?? null) : null,
    message: progress?.message || '',
  };
}

// What the user should know/do about a repository right now.
export function repoHealth(repo, indexStatus) {
  if (!repo) return { kind: 'none' };
  if (repo.status === 'INDEXING') return { kind: repo.indexedAt ? 'syncing' : 'indexing' };
  if (repo.status === 'FAILED') return { kind: repo.indexedAt ? 'sync_failed' : 'failed' };
  if (indexStatus && indexStatus.embedding_current === false) return { kind: 'needs_sync', reason: 'Embedding settings changed since this repository was indexed. Search uses keywords only until you sync.' };
  if (indexStatus && indexStatus.pipeline_current === false) return { kind: 'needs_sync', reason: 'The indexer was upgraded since this repository was indexed. Sync to refresh code-structure data.' };
  if (indexStatus && indexStatus.missing) return { kind: 'needs_sync', reason: 'No index exists in the AI engine for this repository (it was indexed by an older version or the engine data was removed).' };
  if (!repo.indexStats) return { kind: 'needs_sync', reason: 'This repository was indexed by an older version without code-structure data.' };
  return { kind: 'ready' };
}

export const isQueryable = (repo) => Boolean(repo) && (repo.status === 'READY' || Boolean(repo.indexedAt));

// Impact results grouped by the kind of evidence, so uncertain links are never shown as guaranteed.
export function groupImpact(result) {
  const all = [...(result?.direct || []).map((d) => ({ ...d, bucket: 'direct' })),
    ...(result?.inferred || []).map((d) => ({ ...d, bucket: 'inferred' }))];
  const groups = {
    static: { title: 'Direct static dependencies', hint: 'Resolved import of the target, or a use in the same file.', items: [] },
    route: { title: 'Route matches', hint: 'HTTP calls whose literal URL matches the route pattern.', items: [] },
    name: { title: 'Name-based matches', hint: 'The identifier appears in the file but no import was resolved. May be a different thing with the same name.', items: [] },
    inferred: { title: 'Inferred (transitive / indirect)', hint: 'Imports a dependent, or imports the defining file without naming the target. Verify manually.', items: [] },
  };
  for (const d of all) {
    if (d.confidence === 'pattern') groups.route.items.push(d);
    else if (d.confidence === 'name-match') groups.name.items.push(d);
    else if (d.bucket === 'inferred') groups.inferred.items.push(d);
    else groups.static.items.push(d);
  }
  return groups;
}
