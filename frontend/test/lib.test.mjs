// Unit tests for the frontend's pure logic. Run: npm test (node --test, no browser needed).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { linkifyMarkers, splitAbstention, partitionCitations, validationWarnings, citationLabel } from '../src/lib/answer.js';
import { parseLines, readSSE } from '../src/lib/sse.js';
import { layoutModules } from '../src/lib/graphLayout.js';

test('markers become citation links; out-of-range markers are flagged; code is untouched', () => {
  const out = linkifyMarkers('Auth is in `requireAuth` [S1] and [S2, S5]. Code: `arr[S1]`\n```\nx = [S1]\n```', 2);
  assert.match(out, /\[S1\]\(#cite-1\)/);
  assert.match(out, /\[S2\]\(#cite-2\) \[S5\]\(#cite-invalid-5\)/);
  assert.match(out, /`arr\[S1\]`/);
  assert.match(out, /x = \[S1\]/);
});

test('abstention marker is detected and stripped', () => {
  assert.deepEqual(splitAbstention('INSUFFICIENT_CONTEXT: no Stripe code.'), { abstained: true, body: 'no Stripe code.' });
  assert.equal(splitAbstention('Normal answer').abstained, false);
});

test('citations are split into cited vs merely retrieved', () => {
  const cits = [{ index: 1 }, { index: 2 }, { index: 3 }];
  const { cited, other } = partitionCitations(cits, { cited: [3, 1] });
  assert.deepEqual(cited.map((c) => c.index), [1, 3]);
  assert.deepEqual(other.map((c) => c.index), [2]);
  assert.equal(partitionCitations(cits, undefined).cited.length, 3);
});

test('validation warnings and labels', () => {
  const w = validationWarnings({ invalid_markers: ['S9'], unverified_paths: ['src/x.ts'], uncited: true });
  assert.equal(w.length, 3);
  assert.equal(citationLabel({ file_path: 'a/b.js', start_line: 3, end_line: 9 }), 'a/b.js:L3-9');
  assert.equal(citationLabel({ file_path: 'a/b.js', start_line: 3, end_line: 3 }), 'a/b.js:L3');
});

test('SSE parsing handles chunk boundaries and malformed lines', async () => {
  assert.deepEqual(parseLines(['data: {"a":1}', 'data: {bad', ': comment', 'data:{"b":2}']), [{ a: 1 }, { b: 2 }]);
  const enc = new TextEncoder();
  const parts = ['data: {"type":"tok', 'en","token":"Hel"}\n\ndata: {"type":"token","token":"lo"}\n', '\ndata: {"type":"done"}'];
  const body = new ReadableStream({ start(c) { parts.forEach((p) => c.enqueue(enc.encode(p))); c.close(); } });
  const events = [];
  for await (const e of readSSE({ body })) events.push(e);
  assert.deepEqual(events.map((e) => e.type), ['token', 'token', 'done']);
  assert.equal(events.map((e) => e.token || '').join(''), 'Hello');
});

test('module layout places dependents left of dependencies and survives cycles', () => {
  const modules = [{ name: 'frontend' }, { name: 'backend' }, { name: 'engine' }, { name: 'scripts' }];
  const edges = [{ source: 'frontend', target: 'backend', kind: 'api', weight: 3 }, { source: 'backend', target: 'engine', kind: 'api', weight: 2 },
    { source: 'engine', target: 'backend', kind: 'import', weight: 1 }];
  const l = layoutModules(modules, edges);
  const x = Object.fromEntries(l.nodes.map((n) => [n.name, n.x]));
  assert.ok(x.frontend < x.backend);
  assert.equal(l.nodes.length, 4);
  assert.equal(l.links.length, 3);
  assert.ok(l.links.every((k) => k.path.startsWith('M')));
});

test('linkifyMarkers collapses repeated markers into one chip', () => {
  assert.equal(linkifyMarkers('x [S2][S2]. y [S2] [S2] z [S1, S1, S3]', 3),
    'x [S2](#cite-2). y [S2](#cite-2) z [S1](#cite-1) [S3](#cite-3)');
});
