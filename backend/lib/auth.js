// Authentication: password hashing, JWT sessions and the requireAuth middleware.
//
// Replaces the previous `x-user-id` header scheme, where knowing a user's ObjectId was enough to act as
// that user. Requests now need a signed, expiring bearer token (HS256, AUTH_SECRET).
const crypto = require('crypto');
const jwt = require('jsonwebtoken');

const SCRYPT = { N: 16384, r: 8, p: 1, keylen: 64 };

function hashPassword(password) {
  const salt = crypto.randomBytes(16).toString('hex');
  const hash = crypto.scryptSync(password, salt, SCRYPT.keylen, { N: SCRYPT.N, r: SCRYPT.r, p: SCRYPT.p }).toString('hex');
  return { salt, passwordHash: hash, hashAlgo: 'scrypt' };
}

function safeEqualHex(a, b) {
  const ba = Buffer.from(a || '', 'hex');
  const bb = Buffer.from(b || '', 'hex');
  return ba.length === bb.length && ba.length > 0 && crypto.timingSafeEqual(ba, bb);
}

// Returns { ok, needsRehash }. Accounts created before the upgrade used PBKDF2 with 1000 iterations; they
// are verified with the old parameters once and then transparently re-hashed with scrypt.
function verifyPassword(user, password) {
  if (!user || !user.salt || !user.passwordHash) return { ok: false, needsRehash: false };
  if (user.hashAlgo === 'scrypt') {
    const h = crypto.scryptSync(password, user.salt, SCRYPT.keylen, { N: SCRYPT.N, r: SCRYPT.r, p: SCRYPT.p }).toString('hex');
    return { ok: safeEqualHex(h, user.passwordHash), needsRehash: false };
  }
  const legacy = crypto.pbkdf2Sync(password, user.salt, 1000, 64, 'sha512').toString('hex');
  const ok = safeEqualHex(legacy, user.passwordHash);
  return { ok, needsRehash: ok };
}

function validateCredentials(username, password) {
  if (typeof username !== 'string' || typeof password !== 'string') return 'Username and password are required';
  if (!/^[a-zA-Z0-9_.-]{3,32}$/.test(username)) return 'Username must be 3-32 characters (letters, digits, _ . -)';
  if (password.length < 8 || password.length > 128) return 'Password must be 8-128 characters';
  return null;
}

function issueToken(user, secret, ttl = '12h') {
  return jwt.sign({ sub: user._id.toString(), username: user.username }, secret, { algorithm: 'HS256', expiresIn: ttl });
}

function makeRequireAuth({ secret, User }) {
  return async function requireAuth(req, res, next) {
    const header = req.headers.authorization || '';
    const m = header.match(/^Bearer\s+(.+)$/i);
    if (!m) return res.status(401).json({ error: 'Authentication required' });
    let claims;
    try {
      claims = jwt.verify(m[1], secret, { algorithms: ['HS256'] });
    } catch (err) {
      return res.status(401).json({ error: err.name === 'TokenExpiredError' ? 'Session expired, please log in again' : 'Invalid session' });
    }
    try {
      const user = await User.findById(claims.sub);
      if (!user) return res.status(401).json({ error: 'Invalid session' });
      req.user = user;
      next();
    } catch (err) {
      next(err);
    }
  };
}

module.exports = { hashPassword, verifyPassword, validateCredentials, issueToken, makeRequireAuth, safeEqualHex };
