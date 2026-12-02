// Request-level protections: rate limiting, security headers, input validation helpers.
const crypto = require('crypto');

// Fixed-window in-memory rate limiter. Adequate for a single backend instance (this project's deployment);
// a multi-instance deployment would need a shared store, which is intentionally not added here.
function rateLimit({ windowMs, max, key, message }) {
  const hits = new Map();
  const timer = setInterval(() => {
    const now = Date.now();
    for (const [k, v] of hits) if (v.reset <= now) hits.delete(k);
  }, Math.min(windowMs, 60_000));
  timer.unref();
  return function limiter(req, res, next) {
    const k = key(req);
    const now = Date.now();
    let entry = hits.get(k);
    if (!entry || entry.reset <= now) {
      entry = { count: 0, reset: now + windowMs };
      hits.set(k, entry);
    }
    entry.count += 1;
    res.setHeader('RateLimit-Limit', String(max));
    res.setHeader('RateLimit-Remaining', String(Math.max(0, max - entry.count)));
    if (entry.count > max) {
      res.setHeader('Retry-After', String(Math.ceil((entry.reset - now) / 1000)));
      return res.status(429).json({ error: message || 'Too many requests, slow down.' });
    }
    next();
  };
}

function securityHeaders(req, res, next) {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('Referrer-Policy', 'no-referrer');
  res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
  next();
}

// Strict GitHub URL check (mirrors the engine's): https only, github.com only, plain owner/repo[/tree/ref].
const NAME = '[A-Za-z0-9](?:[A-Za-z0-9._-]{0,99})?';
const GITHUB_RE = new RegExp(`^https://(?:www\\.)?github\\.com/(${NAME})/(${NAME})(?:\\.git)?(?:/tree/([A-Za-z0-9._/-]{1,200}))?/?$`);

function normalizeGithubUrl(input) {
  if (typeof input !== 'string') return null;
  let url = input.trim();
  if (url.length > 300) return null;
  if (/^(www\.)?github\.com\//i.test(url)) url = `https://${url}`;
  const m = url.match(GITHUB_RE);
  if (!m) return null;
  let [, owner, repo, ref] = m;
  if (repo.endsWith('.git')) repo = repo.slice(0, -4);
  if (!repo || owner.includes('..') || repo.includes('..') || (ref && (ref.includes('..') || ref.includes('//')))) return null;
  ref = ref ? ref.replace(/\/$/, '') : null;
  return { owner, repo, ref, url: `https://github.com/${owner}/${repo}${ref ? `/tree/${ref}` : ''}` };
}

function repoIdFor(userId, owner, repo) {
  return `${userId}_${owner.toLowerCase()}_${repo.toLowerCase()}`.replace(/[^a-z0-9_]/g, '_');
}

function requestId(req, res, next) {
  req.id = crypto.randomBytes(6).toString('hex');
  res.setHeader('X-Request-Id', req.id);
  next();
}

module.exports = { rateLimit, securityHeaders, normalizeGithubUrl, repoIdFor, requestId };
