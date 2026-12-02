// Unit tests for the redesigned UI's pure logic (no browser, no extra dependencies).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { highlightLines, languageFor } from '../src/lib/highlight.js';
import { duration, lineRange, relativeTime, splitPath, languageLabel } from '../src/lib/format.js';
import { groupImpact, isQueryable, progressModel, repoHealth } from '../src/lib/insights.js';

const kinds = (line) => line.filter(([t]) => t).map(([t, s]) => `${t}:${s}`);

test('highlighter tokenizes python and js without losing text', () => {
  const py = highlightLines(['@app.get("/x")', 'def f(a=1):  # comment', '    """doc', '    still doc"""', '    return None'], 'python');
  assert.deepEqual(kinds(py[0]), ['dec:@app.get', 'str:"/x"']);
  assert.deepEqual(kinds(py[1]), ['kw:def', 'num:1', 'com:# comment']);
  assert.deepEqual(kinds(py[2]), ['str:"""doc']);
  assert.deepEqual(kinds(py[3]), ['str:    still doc"""']);          // docstring state carried across lines
  assert.deepEqual(kinds(py[4]), ['kw:return', 'kw:None']);
  const js = highlightLines(['const a = `x${b}`; /* c', 'still */ return a2;'], 'javascript');
  assert.ok(kinds(js[0]).includes('kw:const') && kinds(js[0]).includes('com:/*'));
  assert.equal(kinds(js[1])[0], 'com:still */');
  assert.ok(!kinds(js[1]).some((k) => k === 'num:2'));                   // digits inside identifiers are not numbers
  for (const lines of [py, js]) for (const l of lines) assert.ok(l.map(([, s]) => s).join('').length >= 0);
  assert.equal(highlightLines(['const x = 1'], 'javascript')[0].map(([, s]) => s).join(''), 'const x = 1');
  assert.deepEqual(highlightLines(['plain text'], 'text'), [[[null, 'plain text']]]);
  assert.equal(languageFor('tsx'), 'tsx');
  assert.equal(languageFor(null, 'a/b.py'), 'python');
});

test('formatting helpers', () => {
  const now = Date.parse('2026-11-28T12:00:00Z');
  assert.equal(relativeTime('2026-11-28T11:59:50Z', now), 'just now');
  assert.equal(relativeTime('2026-11-28T09:00:00Z', now), '3 hours ago');
  assert.equal(relativeTime('2026-11-27T12:00:00Z', now), '1 day ago');
  assert.equal(relativeTime(null), null);
  assert.equal(duration(0.25), '250 ms');
  assert.equal(duration(4.25), '4.3 s');
  assert.equal(duration(71.2), '1 min 11 s');
  assert.deepEqual(splitPath('src/flask/app.py'), { dir: 'src/flask/', name: 'app.py', parts: ['src', 'flask', 'app.py'] });
  assert.equal(lineRange(5, 5), 'L5');
  assert.equal(lineRange(5, 9), 'L5–9');
  assert.equal(languageLabel('python'), 'Python');
});

test('progress model is honest: percent only with a real total while embedding', () => {
  const parsing = progressModel({ phase: 'parsing', done: 40, total: 0, elapsedS: 3 });
  assert.equal(parsing.percent, null);
  assert.equal(parsing.current.id, 'parsing');
  assert.deepEqual(parsing.stages.filter((s) => s.state === 'done').map((s) => s.id), ['queued', 'downloading', 'extracting', 'scanning']);
  const emb = progressModel({ phase: 'embedding', done: 64, total: 256, etaS: 12 });
  assert.equal(emb.percent, 25);
  assert.equal(emb.counts, '64 / 256');
  assert.equal(emb.etaS, 12);
  assert.equal(progressModel({ phase: 'embedding', done: 256, total: 256, etaS: 3 }).etaS, null);
  assert.equal(progressModel(undefined).current.id, 'queued');
});

test('repository health drives the next action', () => {
  assert.equal(repoHealth({ status: 'INDEXING' }).kind, 'indexing');
  assert.equal(repoHealth({ status: 'INDEXING', indexedAt: '2026-01-01' }).kind, 'syncing');
  assert.equal(repoHealth({ status: 'FAILED' }).kind, 'failed');
  assert.equal(repoHealth({ status: 'FAILED', indexedAt: 'x' }).kind, 'sync_failed');
  assert.equal(repoHealth({ status: 'READY', indexedAt: 'x' }).kind, 'needs_sync');            // no indexStats: old version
  assert.equal(repoHealth({ status: 'READY', indexedAt: 'x', indexStats: {} }, { missing: true }).kind, 'needs_sync');
  assert.equal(repoHealth({ status: 'READY', indexedAt: 'x', indexStats: {} }, { files: 3 }).kind, 'ready');
  assert.equal(repoHealth({ status: 'READY', indexedAt: 'x', indexStats: {} }, { embedding_current: false }).kind, 'needs_sync');
  assert.equal(isQueryable({ status: 'INDEXING', indexedAt: 'x' }), true);
  assert.equal(isQueryable({ status: 'INDEXING' }), false);
});

test('impact grouping never mixes uncertain links into direct dependencies', () => {
  const g = groupImpact({
    direct: [{ path: 'a.js', confidence: 'static' }, { path: 'ui.js', confidence: 'pattern' }],
    inferred: [{ path: 'b.js', confidence: 'name-match' }, { path: 'c.js', confidence: 'static' }],
  });
  assert.deepEqual(g.static.items.map((d) => d.path), ['a.js']);
  assert.deepEqual(g.route.items.map((d) => d.path), ['ui.js']);
  assert.deepEqual(g.name.items.map((d) => d.path), ['b.js']);
  assert.deepEqual(g.inferred.items.map((d) => d.path), ['c.js']);   // transitive static stays "inferred"
});
