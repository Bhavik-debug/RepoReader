// Integration tests for the Express API against a throwaway database on the local MongoDB.
// Run: npm test (from backend/). Skips cleanly if MongoDB is not reachable.
const { test, before, after, beforeEach } = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('crypto');
const { Readable } = require('stream');
const mongoose = require('mongoose');
const jwt = require('jsonwebtoken');

const { createApp } = require('../app');
const User = require('../models/User');
const Repository = require('../models/Repository');
const ChatSession = require('../models/ChatSession');

const SECRET = 'test-auth-secret';
const ENGINE_KEY = 'engine-key';
const MONGO = process.env.TEST_MONGODB_URI || `mongodb://localhost:27017/reporeader_test_${crypto.randomBytes(4).toString('hex')}`;

const calls = [];
const engine = {
  baseURL: 'http://engine.test',
  health: async () => ({ status: 200, data: { status: 'ok', qdrant: 'connected', providers: { llm: { model: 'm', key_configured: true } }, provider_errors: {}, privacy: 'p', secret_should_not_leak: 'nvapi-x' } }),
  index: async (body) => { calls.push(['index', body]); return { status: 200, data: { status: 'accepted' } }; },
  remove: async (id) => { calls.push(['remove', id]); return { status: 200, data: { deleted: true } }; },
  file: async (id, params) => { calls.push(['file', id, params]); return params.path === 'missing.js' ? { status: 404, data: { detail: 'File is not part of the indexed repository.' } } : { status: 200, data: { path: params.path, lines: ['x'] } }; },
  status: async (id) => (id.includes('missing') ? { status: 404, data: { detail: 'no index' } } : { status: 200, data: { files: 3, stats: {} } }),
  architecture: async (id) => ({ status: 200, data: { graph: { repo: id } } }),
  symbols: async () => ({ status: 200, data: { results: [] } }),
  impact: async (id, body) => { calls.push(['impact', id, body]); return { status: 200, data: { target: body } }; },
  chatStream: async (body) => {
    calls.push(['chat', body]);
    const ev = (o) => `data: ${JSON.stringify(o)}\n\n`;
    const cit = { index: 1, marker: 'S1', file_path: 'src/a.js', file_name: 'a.js', start_line: 1, end_line: 3, symbol_name: 'login', raw_code_content: 'x', cited: false };
    const chunks = [ev({ type: 'citations', citations: [cit] }), ev({ type: 'provider', model: 'm', fallback: false }),
      ev({ type: 'token', token: 'Login is in `login` ' }), ev({ type: 'token', token: '[S1].' }),
      ev({ type: 'validation', cited: [1], invalid_markers: [], unverified_paths: [], abstained: false, uncited: false, citations: [{ ...cit, cited: true }] }),
      ev({ type: 'done' })];
    return { status: 200, data: Readable.from(chunks) };
  },
};

let server; let base; let skip = false;
const quiet = { log() {}, error() {} };

before(async () => {
  try {
    await mongoose.connect(MONGO, { serverSelectionTimeoutMS: 3000 });
  } catch (e) {
    skip = true;
    return;
  }
  await mongoose.connection.syncIndexes();
  const app = createApp({ authSecret: SECRET, engine, engineKey: ENGINE_KEY, callbackSecret: ENGINE_KEY, logger: quiet,
    rateLimits: { auth: 1000, query: 5, index: 1000, api: 10000 } });
  server = app.listen(0);
  base = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  if (server) server.close();
  if (!skip) {
    await mongoose.connection.dropDatabase();
    await mongoose.disconnect();
  }
});

beforeEach(() => { calls.length = 0; });

const req = async (method, path, { token, body, headers = {} } = {}) => {
  const r = await fetch(base + path, {
    method,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...headers },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await r.text();
  let json; try { json = JSON.parse(text); } catch (e) { json = undefined; }
  return { status: r.status, json, text, headers: r.headers };
};

async function userWithToken(name) {
  const username = `${name}_${crypto.randomBytes(3).toString('hex')}`;
  assert.equal((await req('POST', '/api/auth/register', { body: { username, password: 'correct-horse' } })).status, 201);
  const r = await req('POST', '/api/auth/login', { body: { username, password: 'correct-horse' } });
  assert.equal(r.status, 200);
  return { token: r.json.token, id: r.json.user.id };
}

async function readyRepo(user, name = 'cors') {
  const r = await req('POST', '/api/repos/index', { token: user.token, body: { repoUrl: `https://github.com/expressjs/${name}` } });
  assert.equal(r.status, 200);
  const cb = await req('POST', `/api/repos/${r.json.repoId}/callback`, { headers: { 'X-Engine-Key': ENGINE_KEY },
    body: { status: 'READY', chunkCount: 10, fileCount: 3, stats: { mode: 'full' } } });
  assert.equal(cb.status, 200);
  return r.json.repoId;
}

test('registration validates input and login issues a JWT', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  assert.equal((await req('POST', '/api/auth/register', { body: { username: 'ab', password: 'correct-horse' } })).status, 400);
  assert.equal((await req('POST', '/api/auth/register', { body: { username: 'valid_name', password: 'short' } })).status, 400);
  assert.equal((await req('POST', '/api/auth/register', { body: { username: { $gt: '' }, password: 'correct-horse' } })).status, 400);
  const u = await userWithToken('alice');
  const claims = jwt.verify(u.token, SECRET);
  assert.equal(claims.sub, u.id);
  assert.equal((await req('GET', '/api/auth/me', { token: u.token })).json.user.id, u.id);
  const bad = await req('POST', '/api/auth/login', { body: { username: 'nobody_here', password: 'whatever1' } });
  assert.equal(bad.status, 401);
});

test('the old x-user-id header, forged and expired tokens are rejected', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const u = await userWithToken('bob');
  assert.equal((await req('GET', '/api/repos', { headers: { 'x-user-id': u.id } })).status, 401);
  const forged = jwt.sign({ sub: u.id }, 'not-the-secret');
  assert.equal((await req('GET', '/api/repos', { token: forged })).status, 401);
  const expired = jwt.sign({ sub: u.id, exp: Math.floor(Date.now() / 1000) - 10 }, SECRET);
  const r = await req('GET', '/api/repos', { token: expired });
  assert.equal(r.status, 401);
  assert.match(r.json.error, /expired/);
  const none = jwt.sign({ sub: u.id }, '', { algorithm: 'none' });
  assert.equal((await req('GET', '/api/repos', { token: none })).status, 401);
});

test('legacy PBKDF2 accounts can log in and are upgraded to scrypt', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const salt = crypto.randomBytes(16).toString('hex');
  const hash = crypto.pbkdf2Sync('old-password', salt, 1000, 64, 'sha512').toString('hex');
  await User.create({ username: 'legacy_user', salt, passwordHash: hash });
  const r = await req('POST', '/api/auth/login', { body: { username: 'legacy_user', password: 'old-password' } });
  assert.equal(r.status, 200);
  const after = await User.findOne({ username: 'legacy_user' });
  assert.equal(after.hashAlgo, 'scrypt');
  assert.notEqual(after.passwordHash, hash);
  assert.equal((await req('POST', '/api/auth/login', { body: { username: 'legacy_user', password: 'old-password' } })).status, 200);
});

test('indexing validates GitHub URLs and calls the engine with a normalised URL', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const u = await userWithToken('carol');
  for (const bad of ['http://169.254.169.254/latest', 'https://gitlab.com/a/b', 'https://github.com/a', 'file:///etc/passwd',
    'https://github.com/a/b/tree/../../x', 'https://user:pw@github.com/a/b']) {
    assert.equal((await req('POST', '/api/repos/index', { token: u.token, body: { repoUrl: bad } })).status, 400, bad);
  }
  const r = await req('POST', '/api/repos/index', { token: u.token, body: { repoUrl: 'github.com/expressjs/cors/' } });
  assert.equal(r.status, 200);
  assert.equal(r.json.status, 'INDEXING');
  assert.deepEqual(calls[0], ['index', { repo_url: 'https://github.com/expressjs/cors', repo_id: r.json.repoId, github_token: null, mode: 'incremental' }]);
});

test('engine callbacks require the shared secret and drive status/progress', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const u = await userWithToken('dave');
  const { json: repo } = await req('POST', '/api/repos/index', { token: u.token, body: { repoUrl: 'https://github.com/pallets/flask' } });
  const path = `/api/repos/${repo.repoId}/callback`;
  assert.equal((await req('POST', path, { body: { status: 'READY' } })).status, 401);
  assert.equal((await req('POST', path, { headers: { 'X-Engine-Key': 'wrong' }, body: { status: 'READY' } })).status, 401);
  await req('POST', path, { headers: { 'X-Engine-Key': ENGINE_KEY }, body: { status: 'INDEXING', progress: { phase: 'embedding', done: 5, total: 10, message: 'Embedded 5/10' } } });
  let r = await req('GET', `/api/repos/${repo.repoId}`, { token: u.token });
  assert.equal(r.json.progress.phase, 'embedding');
  await req('POST', path, { headers: { 'X-Engine-Key': ENGINE_KEY }, body: { status: 'FAILED', error: 'x'.repeat(1000) } });
  r = await req('GET', `/api/repos/${repo.repoId}`, { token: u.token });
  assert.equal(r.json.status, 'FAILED');
  assert.equal(r.json.errorMessage.length, 300);
});

test('users cannot access each other\'s repositories, files, graphs or chats', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const owner = await userWithToken('owner');
  const intruder = await userWithToken('intruder');
  const repoId = await readyRepo(owner);
  const chat = await req('POST', '/api/chats', { token: owner.token, body: { repoId } });
  assert.equal(chat.status, 201);
  const sid = chat.json.sessionId;

  const probes = [
    ['GET', `/api/repos/${repoId}`], ['DELETE', `/api/repos/${repoId}`], ['GET', `/api/repos/${repoId}/file?path=src/a.js`],
    ['GET', `/api/repos/${repoId}/architecture`], ['GET', `/api/repos/${repoId}/symbols?q=a`],
    ['POST', `/api/repos/${repoId}/impact`, { kind: 'file', target: 'src/a.js' }], ['POST', `/api/repos/${repoId}/sync`],
    ['GET', `/api/chats/repo/${repoId}`], ['GET', `/api/chats/${sid}`], ['DELETE', `/api/chats/${sid}`],
    ['POST', `/api/chats/${sid}/query`, { question: 'hi' }], ['POST', '/api/chats', { repoId }],
  ];
  for (const [m, p, body] of probes) {
    const r = await req(m, p, { token: intruder.token, body });
    assert.equal(r.status, 404, `${m} ${p} -> ${r.status}`);
  }
  assert.equal(calls.filter((c) => c[0] !== 'index').length, 0, 'engine must never be called for a foreign repo');
  assert.equal((await req('GET', '/api/repos', { token: intruder.token })).json.length, 0);
  assert.equal((await req('GET', `/api/repos/${repoId}`, { token: owner.token })).status, 200);
});

test('chat query relays SSE and persists the turn with validated citations', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const u = await userWithToken('erin');
  const repoId = await readyRepo(u, 'session');
  const { json: s } = await req('POST', '/api/chats', { token: u.token, body: { repoId } });
  assert.equal((await req('POST', `/api/chats/${s.sessionId}/query`, { token: u.token, body: { question: 'x'.repeat(2001) } })).status, 413);
  const r = await req('POST', `/api/chats/${s.sessionId}/query`, { token: u.token, body: { question: 'Where is login?' } });
  assert.equal(r.status, 200);
  assert.match(r.text, /"type":"validation"/);
  const saved = await ChatSession.findOne({ sessionId: s.sessionId });
  assert.equal(saved.messages.length, 2);
  const a = saved.messages[1];
  assert.equal(a.content, 'Login is in `login` [S1].');
  assert.deepEqual(a.validation.cited, [1]);
  assert.equal(a.citations[0].cited, true);
  assert.equal(a.citations[0].symbol_name, 'login');
  assert.equal(a.provider.model, 'm');
  assert.equal(saved.title, 'Where is login?');
  const chatCall = calls.find((c) => c[0] === 'chat')[1];
  assert.equal(chatCall.repo_id, repoId);
});

test('query rate limit returns 429', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const u = await userWithToken('frank');
  const repoId = await readyRepo(u, 'compression');
  const { json: s } = await req('POST', '/api/chats', { token: u.token, body: { repoId } });
  const statuses = [];
  for (let i = 0; i < 7; i += 1) statuses.push((await req('POST', `/api/chats/${s.sessionId}/query`, { token: u.token, body: { question: `q${i}` } })).status);
  assert.ok(statuses.includes(429), statuses.join(','));
});

test('file, impact and delete proxy to the engine for the owner', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const u = await userWithToken('grace');
  const repoId = await readyRepo(u, 'morgan');
  const f = await req('GET', `/api/repos/${repoId}/file?path=missing.js`, { token: u.token });
  assert.equal(f.status, 404);
  assert.match(f.json.error, /not part of the indexed/);
  assert.equal((await req('POST', `/api/repos/${repoId}/impact`, { token: u.token, body: { kind: 'bogus', target: 'x' } })).status, 400);
  assert.equal((await req('POST', `/api/repos/${repoId}/impact`, { token: u.token, body: { kind: 'symbol', target: 'login' } })).status, 200);
  assert.equal((await req('DELETE', `/api/repos/${repoId}`, { token: u.token })).status, 200);
  assert.ok(calls.some((c) => c[0] === 'remove' && c[1] === repoId));
  assert.equal(await Repository.countDocuments({ repoId }), 0);
});

test('malformed JSON and unknown routes return JSON errors, with security headers', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const r = await fetch(`${base}/api/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{bad' });
  assert.equal(r.status, 400);
  assert.equal(r.headers.get('x-content-type-options'), 'nosniff');
  assert.equal(r.headers.get('x-powered-by'), null);
  assert.equal((await req('GET', '/api/nope')).status, 404);
});

test('a previously indexed repository stays queryable while it re-syncs', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const u = await userWithToken('henry');
  const repoId = await readyRepo(u, 'body-parser');
  const sync = await req('POST', `/api/repos/${repoId}/sync`, { token: u.token, body: {} });
  assert.equal(sync.json.status, 'INDEXING');
  const { status, json: s } = await req('POST', '/api/chats', { token: u.token, body: { repoId } });
  assert.equal(status, 201);
  assert.equal((await req('POST', `/api/chats/${s.sessionId}/query`, { token: u.token, body: { question: 'still works?' } })).status, 200);
  // progress ticks are stored, and ignored once the job has finished
  const cb = `/api/repos/${repoId}/callback`;
  await req('POST', cb, { headers: { 'X-Engine-Key': ENGINE_KEY }, body: { status: 'INDEXING', progress: { phase: 'embedding', done: 3, total: 9, message: 'x', elapsedS: 1.5, etaS: 4 } } });
  let r = await req('GET', `/api/repos/${repoId}`, { token: u.token });
  assert.equal(r.json.progress.etaS, 4);
  await req('POST', cb, { headers: { 'X-Engine-Key': ENGINE_KEY }, body: { status: 'READY', chunkCount: 3 } });
  await req('POST', cb, { headers: { 'X-Engine-Key': ENGINE_KEY }, body: { status: 'INDEXING', progress: { phase: 'late' } } });
  r = await req('GET', `/api/repos/${repoId}`, { token: u.token });
  assert.equal(r.json.status, 'READY');
  assert.notEqual(r.json.progress.phase, 'late');
  // a repo that never finished indexing is not queryable
  const fresh = await req('POST', '/api/repos/index', { token: u.token, body: { repoUrl: 'https://github.com/expressjs/morgan' } });
  assert.equal((await req('POST', '/api/chats', { token: u.token, body: { repoId: fresh.json.repoId } })).status, 409);
});

test('index-status and system-status routes are authenticated and leak nothing extra', async (t) => {
  if (skip) return t.skip('MongoDB not reachable');
  const u = await userWithToken('ivy');
  const repoId = await readyRepo(u, 'cookie-parser');
  assert.equal((await req('GET', `/api/repos/${repoId}/index-status`)).status, 401);
  assert.equal((await req('GET', `/api/repos/${repoId}/index-status`, { token: u.token })).json.files, 3);
  const sys = await req('GET', '/api/system/status', { token: u.token });
  assert.equal(sys.status, 200);
  assert.equal(sys.json.providers.llm.model, 'm');
  assert.ok(!sys.text.includes('nvapi'));
  assert.equal((await req('GET', '/api/system/status')).status, 401);
});
