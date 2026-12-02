// Express API: users, repository ownership, chat history; proxies analysis requests to the internal engine.
//
// Every repository-scoped route resolves the repository by (repoId, userId) before touching the engine, so a
// user can never read another user's index, files, graph or chats. The engine itself is not reachable from
// the browser and requires the shared ENGINE_API_KEY.
const express = require('express');
const cors = require('cors');
const mongoose = require('mongoose');
const { v4: uuidv4 } = require('uuid');

const User = require('./models/User');
const Repository = require('./models/Repository');
const ChatSession = require('./models/ChatSession');
const { issueToken, makeRequireAuth, validateCredentials, safeEqualHex } = require('./lib/auth');
const { rateLimit, securityHeaders, normalizeGithubUrl, repoIdFor, requestId } = require('./lib/security');
const { createEngineClient } = require('./lib/engine');

const STALE_INDEXING_MS = 30 * 60 * 1000;
const MAX_HISTORY_MESSAGES = 10;
const MAX_QUESTION_CHARS = 2000;

function createApp(config) {
  const {
    authSecret, engineUrl, engineKey, callbackSecret = engineKey, corsOrigins = [], logger = console,
    rateLimits = {},
  } = config;
  if (!authSecret) throw new Error('authSecret is required');
  const engine = config.engine || createEngineClient({ baseURL: engineUrl, apiKey: engineKey });
  const requireAuth = makeRequireAuth({ secret: authSecret, User });
  const app = express();

  app.disable('x-powered-by');
  app.set('trust proxy', 'loopback');
  app.use(requestId);
  app.use(securityHeaders);
  app.use(cors({ origin: corsOrigins.length ? corsOrigins : false }));
  app.use(express.json({ limit: '100kb' }));
  app.use((req, res, next) => {
    const t = Date.now();
    res.on('finish', () => {
      if (req.path !== '/health') logger.log(`${req.id} ${req.method} ${req.path} -> ${res.statusCode} ${Date.now() - t}ms`);
    });
    next();
  });

  const byIp = (req) => req.ip;
  const byUser = (req) => (req.user ? req.user._id.toString() : req.ip);
  const authLimiter = rateLimit({ windowMs: 15 * 60_000, max: rateLimits.auth || 20, key: byIp, message: 'Too many login attempts. Try again later.' });
  const indexLimiter = rateLimit({ windowMs: 10 * 60_000, max: rateLimits.index || 10, key: byUser, message: 'Too many indexing requests. Try again in a few minutes.' });
  const queryLimiter = rateLimit({ windowMs: 60_000, max: rateLimits.query || 20, key: byUser, message: 'Too many questions per minute. Slow down a little.' });
  const apiLimiter = rateLimit({ windowMs: 60_000, max: rateLimits.api || 300, key: byIp });
  app.use('/api', apiLimiter);

  const wrap = (fn) => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);

  async function ownedRepo(req, res) {
    const repo = await Repository.findOne({ repoId: String(req.params.repoId), userId: req.user._id });
    if (!repo) res.status(404).json({ error: 'Repository not found' });
    return repo;
  }

  function relay(res, r) {
    if (r.status >= 200 && r.status < 300) return res.json(r.data);
    const detail = (r.data && (r.data.detail || r.data.error)) || 'AI engine error';
    return res.status(r.status === 401 ? 502 : r.status).json({ error: typeof detail === 'string' ? detail : 'AI engine error' });
  }

  // ------------------------------------------------------------------------------------ health ------
  app.get('/health', wrap(async (req, res) => {
    const mongo = ['disconnected', 'connected', 'connecting', 'disconnecting'][mongoose.connection.readyState] || 'unknown';
    const r = await engine.health(req.query.probe === '1' || req.query.probe === 'true');
    const engineBody = r.status === 200 ? { reachable: true, ...r.data } : { reachable: false, error: r.data && r.data.detail };
    const ok = mongo === 'connected' && engineBody.reachable && engineBody.status === 'ok';
    res.status(ok ? 200 : 503).json({ status: ok ? 'ok' : 'degraded', mongo, engine: engineBody });
  }));

  // Provider configuration for the System page (no secrets: the engine's public view only).
  app.get('/api/system/status', requireAuth, wrap(async (req, res) => {
    const r = await engine.health(req.query.probe === '1');
    if (r.status !== 200) return res.json({ engine: { reachable: false }, mongo: mongoose.connection.readyState === 1 });
    const { providers, provider_errors: errors, privacy, reachability, qdrant, status } = r.data;
    res.json({ engine: { reachable: true, status, qdrant }, mongo: mongoose.connection.readyState === 1, providers, errors, privacy, reachability });
  }));

  // -------------------------------------------------------------------------------------- auth ------
  app.post('/api/auth/register', authLimiter, wrap(async (req, res) => {
    const { username, password } = req.body || {};
    const problem = validateCredentials(username, password);
    if (problem) return res.status(400).json({ error: problem });
    const existing = await User.findOne({ username: username.toLowerCase() });
    if (existing) return res.status(409).json({ error: 'Username is already taken' });
    const user = new User({ username: username.toLowerCase() });
    user.setPassword(password);
    await user.save();
    res.status(201).json({ message: 'Registration successful', user: { id: user._id, username: user.username } });
  }));

  app.post('/api/auth/login', authLimiter, wrap(async (req, res) => {
    const { username, password } = req.body || {};
    if (typeof username !== 'string' || typeof password !== 'string') {
      return res.status(400).json({ error: 'Username and password are required' });
    }
    const user = await User.findOne({ username: username.toLowerCase() });
    const check = user ? user.validatePassword(password) : { ok: false };
    if (!check.ok) return res.status(401).json({ error: 'Invalid username or password' });
    if (check.needsRehash) {
      user.setPassword(password);
      await user.save();
    }
    res.json({ message: 'Login successful', token: issueToken(user, authSecret), user: { id: user._id, username: user.username } });
  }));

  app.get('/api/auth/me', requireAuth, (req, res) => res.json({ user: { id: req.user._id, username: req.user.username } }));

  // ----------------------------------------------------------------------------- repositories ------
  // A repository that has completed at least one index stays queryable while it re-syncs (or after a failed
  // sync): the engine only commits a new index atomically, so the previous one remains valid meanwhile.
  const isQueryable = (repo) => repo.status === 'READY' || Boolean(repo.indexedAt);
  const isStale = (repo) => !repo.indexingStartedAt || (Date.now() - new Date(repo.indexingStartedAt).getTime()) > STALE_INDEXING_MS;

  async function startIndexing(repository, { githubToken, mode }) {
    const r = await engine.index({ repo_url: repository.repoUrl, repo_id: repository.repoId, github_token: githubToken || null, mode });
    if (r.status >= 300) {
      repository.status = 'FAILED';
      repository.errorMessage = (r.data && r.data.detail) || 'AI engine rejected the indexing request.';
      await repository.save();
    }
  }

  app.post('/api/repos/index', requireAuth, indexLimiter, wrap(async (req, res) => {
    const { repoUrl, githubToken, force } = req.body || {};
    const parsed = normalizeGithubUrl(repoUrl);
    if (!parsed) return res.status(400).json({ error: 'Enter a public GitHub repository URL like https://github.com/owner/repo' });
    if (githubToken !== undefined && githubToken !== null && (typeof githubToken !== 'string' || githubToken.length > 300)) {
      return res.status(400).json({ error: 'Invalid GitHub token' });
    }
    const repoId = repoIdFor(req.user._id.toString(), parsed.owner, parsed.repo);
    let repository = await Repository.findOne({ repoId, userId: req.user._id });
    if (repository) {
      if (repository.status === 'READY' && !force) return res.json(repository);
      if (repository.status === 'INDEXING' && !isStale(repository)) return res.json(repository);
      Object.assign(repository, { status: 'INDEXING', errorMessage: undefined, repoUrl: parsed.url, ref: parsed.ref,
        indexingStartedAt: new Date(), progress: { phase: 'queued', done: 0, total: 0, message: 'Queued', updatedAt: new Date() } });
    } else {
      repository = new Repository({ repoId, repoUrl: parsed.url, owner: parsed.owner, name: parsed.repo, ref: parsed.ref,
        userId: req.user._id, status: 'INDEXING', indexingStartedAt: new Date(),
        progress: { phase: 'queued', done: 0, total: 0, message: 'Queued', updatedAt: new Date() } });
    }
    await repository.save();
    await startIndexing(repository, { githubToken, mode: 'incremental' });
    res.json(repository);
  }));

  // Re-sync with the latest commit: only changed files are re-embedded (engine incremental mode).
  app.post('/api/repos/:repoId/sync', requireAuth, indexLimiter, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (!repo) return;
    if (repo.status === 'INDEXING' && !isStale(repo)) return res.status(409).json({ error: 'Indexing is already in progress' });
    Object.assign(repo, { status: 'INDEXING', errorMessage: undefined, indexingStartedAt: new Date(),
      progress: { phase: 'queued', done: 0, total: 0, message: 'Queued', updatedAt: new Date() } });
    await repo.save();
    await startIndexing(repo, { githubToken: req.body && req.body.githubToken, mode: req.body && req.body.full ? 'full' : 'incremental' });
    res.json(repo);
  }));

  app.get('/api/repos', requireAuth, wrap(async (req, res) => {
    res.json(await Repository.find({ userId: req.user._id }).sort({ createdAt: -1 }));
  }));

  app.get('/api/repos/:repoId', requireAuth, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (repo) res.json(repo);
  }));

  app.delete('/api/repos/:repoId', requireAuth, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (!repo) return;
    const r = await engine.remove(repo.repoId);
    if (r.status >= 300 && r.status !== 404) return res.status(502).json({ error: 'Could not delete the index in the AI engine; try again.' });
    await ChatSession.deleteMany({ repoId: repo.repoId, userId: req.user._id });
    await repo.deleteOne();
    res.json({ success: true });
  }));

  app.get('/api/repos/:repoId/file', requireAuth, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (!repo) return;
    const { path: filePath, start, end } = req.query;
    if (typeof filePath !== 'string' || !filePath || filePath.length > 1000) return res.status(400).json({ error: 'path is required' });
    const toInt = (v) => (v === undefined ? undefined : Math.max(1, parseInt(v, 10) || 1));
    relay(res, await engine.file(repo.repoId, { path: filePath, start: toInt(start), end: toInt(end) }));
  }));

  // Engine-side index state; { missing: true } when the engine has no index (repo must be re-synced).
  app.get('/api/repos/:repoId/index-status', requireAuth, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (!repo) return;
    const r = await engine.status(repo.repoId);
    if (r.status === 404) return res.json({ missing: true });
    relay(res, r);
  }));

  app.get('/api/repos/:repoId/architecture', requireAuth, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (repo) relay(res, await engine.architecture(repo.repoId));
  }));

  app.get('/api/repos/:repoId/symbols', requireAuth, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (!repo) return;
    const q = typeof req.query.q === 'string' ? req.query.q.slice(0, 200) : '';
    relay(res, await engine.symbols(repo.repoId, { q, limit: 50 }));
  }));

  app.post('/api/repos/:repoId/impact', requireAuth, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (!repo) return;
    const { kind, target, file } = req.body || {};
    if (!['file', 'symbol', 'route'].includes(kind) || typeof target !== 'string' || !target || target.length > 500) {
      return res.status(400).json({ error: 'kind (file|symbol|route) and target are required' });
    }
    relay(res, await engine.impact(repo.repoId, { kind, target, file: typeof file === 'string' ? file : undefined }));
  }));

  // Engine -> backend status callback. Authenticated with the shared secret (it is not a user route).
  app.post('/api/repos/:repoId/callback', wrap(async (req, res) => {
    const provided = req.headers['x-engine-key'];
    if (callbackSecret) {
      const a = Buffer.from(String(provided || '')).toString('hex');
      const b = Buffer.from(callbackSecret).toString('hex');
      if (!provided || !safeEqualHex(a, b)) return res.status(401).json({ error: 'Unauthorized' });
    }
    const { status, error, chunkCount, fileCount, progress, stats } = req.body || {};
    const repo = await Repository.findOne({ repoId: String(req.params.repoId) });
    if (!repo) return res.status(404).json({ error: 'Repository not found' });
    if (status === 'INDEXING') {
      // single atomic update per progress tick; ignored if the job already finished
      const p = progress || {};
      const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined);
      await Repository.updateOne({ _id: repo._id, status: 'INDEXING' }, { $set: { progress: {
        phase: String(p.phase || '').slice(0, 32), done: num(p.done), total: num(p.total),
        message: String(p.message || '').slice(0, 200), elapsedS: num(p.elapsedS), etaS: num(p.etaS), updatedAt: new Date(),
      } } });
      return res.json({ success: true });
    } else if (status === 'READY') {
      Object.assign(repo, { status: 'READY', errorMessage: undefined, indexedAt: new Date(), chunkCount, fileCount,
        indexStats: stats, progress: { phase: 'done', done: 1, total: 1, message: 'Index ready', updatedAt: new Date() } });
    } else {
      Object.assign(repo, { status: 'FAILED', errorMessage: String(error || 'Indexing failed in the AI engine.').slice(0, 300) });
    }
    await repo.save();
    res.json({ success: true });
  }));

  // -------------------------------------------------------------------------------------- chats -----
  app.post('/api/chats', requireAuth, wrap(async (req, res) => {
    const { repoId, title } = req.body || {};
    if (typeof repoId !== 'string' || !repoId) return res.status(400).json({ error: 'Repository ID is required' });
    const repo = await Repository.findOne({ repoId, userId: req.user._id });
    if (!repo) return res.status(404).json({ error: 'Repository not found' });
    if (!isQueryable(repo)) return res.status(409).json({ error: 'Repository is not indexed yet' });
    const session = new ChatSession({ sessionId: uuidv4(), repoId, userId: req.user._id,
      title: typeof title === 'string' && title.trim() ? title.slice(0, 80) : 'New Chat Session', messages: [] });
    await session.save();
    res.status(201).json(session);
  }));

  app.get('/api/chats/repo/:repoId', requireAuth, wrap(async (req, res) => {
    const repo = await ownedRepo(req, res);
    if (!repo) return;
    res.json(await ChatSession.find({ repoId: repo.repoId, userId: req.user._id }).sort({ createdAt: -1 }).select('-messages'));
  }));

  app.get('/api/chats/:sessionId', requireAuth, wrap(async (req, res) => {
    const session = await ChatSession.findOne({ sessionId: String(req.params.sessionId), userId: req.user._id });
    if (!session) return res.status(404).json({ error: 'Chat session not found' });
    res.json(session);
  }));

  app.delete('/api/chats/:sessionId', requireAuth, wrap(async (req, res) => {
    const result = await ChatSession.findOneAndDelete({ sessionId: String(req.params.sessionId), userId: req.user._id });
    if (!result) return res.status(404).json({ error: 'Chat session not found' });
    res.json({ success: true, message: 'Chat session deleted successfully' });
  }));

  // Persist one Q&A turn atomically ($push) so fast follow-ups never overwrite each other.
  async function appendTurn(sessionId, userId, question, answer) {
    await ChatSession.updateOne({ sessionId, userId }, {
      $push: { messages: { $each: [
        { role: 'user', content: question },
        { role: 'assistant', content: answer.text || '❌ No response generated.', citations: answer.citations,
          validation: answer.validation, provider: answer.provider },
      ] } },
    });
    await ChatSession.updateOne({ sessionId, userId, title: 'New Chat Session' },
      { $set: { title: question.slice(0, 40) + (question.length > 40 ? '...' : '') } });
  }

  app.post('/api/chats/:sessionId/query', requireAuth, queryLimiter, wrap(async (req, res) => {
    const sessionId = String(req.params.sessionId);
    const question = typeof (req.body || {}).question === 'string' ? req.body.question.trim() : '';
    if (!question) return res.status(400).json({ error: 'Question content is required' });
    if (question.length > MAX_QUESTION_CHARS) return res.status(413).json({ error: `Question is too long (max ${MAX_QUESTION_CHARS} characters)` });
    const session = await ChatSession.findOne({ sessionId, userId: req.user._id });
    if (!session) return res.status(404).json({ error: 'Chat session not found' });
    const repo = await Repository.findOne({ repoId: session.repoId, userId: req.user._id });
    if (!repo || !isQueryable(repo)) return res.status(409).json({ error: 'Repository is not indexed' });

    res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive', 'X-Accel-Buffering': 'no' });
    const send = (obj) => res.write(`data: ${JSON.stringify(obj)}\n\n`);

    const chatHistory = session.messages
      .filter((m) => m.role === 'user' || (m.content && !m.content.startsWith('❌')))
      .slice(-MAX_HISTORY_MESSAGES)
      .map((m) => ({ role: m.role, content: m.content.slice(0, 8000) }));

    // Abort the engine/LLM call if the browser goes away (saves provider quota).
    const controller = new AbortController();
    let finished = false;
    res.on('close', () => { if (!finished) controller.abort(); });

    let upstream;
    try {
      upstream = await engine.chatStream({ repo_id: session.repoId, question, chat_history: chatHistory }, controller.signal);
    } catch (err) {
      send({ type: 'error', error: `AI engine unreachable at ${engine.baseURL}. Is it running?` });
      finished = true;
      return res.end();
    }
    if (upstream.status !== 200) {
      let body = '';
      for await (const chunk of upstream.data) body += chunk.toString();
      let detail = `AI engine returned HTTP ${upstream.status}`;
      try { detail = JSON.parse(body).detail || detail; } catch (e) { /* not JSON */ }
      send({ type: 'error', error: typeof detail === 'string' ? detail : 'AI engine error' });
      finished = true;
      return res.end();
    }

    const answer = { text: '', citations: [], validation: undefined, provider: undefined };
    let buffer = '';
    upstream.data.on('data', (chunk) => {
      res.write(chunk);
      buffer += chunk.toString();
      const lines = buffer.split('\n');
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        let data;
        try { data = JSON.parse(line.slice(6)); } catch (e) { continue; }
        if (data.type === 'token') answer.text += data.token;
        else if (data.type === 'citations') answer.citations = data.citations;
        else if (data.type === 'validation') { answer.validation = data; answer.citations = data.citations || answer.citations; }
        else if (data.type === 'provider') answer.provider = { model: data.model, fallback: data.fallback };
        else if (data.type === 'error') answer.text += `\n❌ Error: ${data.error}`;
      }
    });
    upstream.data.on('end', async () => {
      finished = true;
      try {
        // save BEFORE closing: the next question's history is read from Mongo
        if (answer.validation) delete answer.validation.citations;
        await appendTurn(sessionId, req.user._id, question, answer);
      } catch (err) {
        logger.error(`${req.id} failed to save chat turn: ${err.message}`);
      }
      res.end();
    });
    upstream.data.on('error', (err) => {
      finished = true;
      if (err.name !== 'CanceledError' && err.code !== 'ERR_CANCELED') {
        send({ type: 'error', error: 'AI engine stream error' });
      }
      res.end();
    });
  }));

  // ------------------------------------------------------------------------------- errors -----------
  app.use('/api', (req, res) => res.status(404).json({ error: 'Not found' }));
  // eslint-disable-next-line no-unused-vars
  app.use((err, req, res, next) => {
    if (err.type === 'entity.too.large') return res.status(413).json({ error: 'Request body too large' });
    if (err.type === 'entity.parse.failed') return res.status(400).json({ error: 'Malformed JSON' });
    logger.error(`${req.id} unhandled error: ${err.stack || err.message}`);
    if (res.headersSent) return res.end();
    const dbDown = err.name && /Mongo|Mongoose/.test(err.name);
    res.status(dbDown ? 503 : 500).json({ error: dbDown ? 'Database unavailable. Is MongoDB running? (docker compose up -d)' : 'Internal server error' });
  });

  return app;
}

// The engine runs indexing in-process, so INDEXING jobs older than the stale window cannot complete after a
// restart: mark them FAILED so the UI offers Retry (a late READY callback still overrides this).
async function failOrphanedJobs(logger = console) {
  const cutoff = new Date(Date.now() - STALE_INDEXING_MS);
  const r = await Repository.updateMany(
    { status: 'INDEXING', $or: [{ indexingStartedAt: { $lt: cutoff } }, { indexingStartedAt: { $exists: false } }] },
    { $set: { status: 'FAILED', errorMessage: 'Indexing was interrupted. Click Retry to index again.' } },
  );
  if (r.modifiedCount) logger.log(`Marked ${r.modifiedCount} interrupted indexing job(s) as FAILED.`);
}

module.exports = { createApp, failOrphanedJobs };
