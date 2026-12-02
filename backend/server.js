// Boot: load the root .env, connect MongoDB, start the API.
const path = require('path');
const crypto = require('crypto');
const dotenv = require('dotenv');
const mongoose = require('mongoose');

dotenv.config({ path: path.join(__dirname, '..', '.env') });
const { createApp, failOrphanedJobs } = require('./app');

const PORT = process.env.PORT || 5000;
const PYTHON_PORT = process.env.PYTHON_PORT || 8000;
const ENGINE_URL = process.env.PYTHON_ENGINE_URL || `http://127.0.0.1:${PYTHON_PORT}`;
const MONGODB_URI = process.env.MONGODB_URI || 'mongodb://localhost:27017/reporeader';

let authSecret = process.env.AUTH_SECRET;
if (!authSecret) {
  if (process.env.NODE_ENV === 'production') {
    console.error('AUTH_SECRET must be set in production.');
    process.exit(1);
  }
  authSecret = crypto.randomBytes(32).toString('hex');
  console.warn('AUTH_SECRET is not set: using a random per-process secret (sessions end when the backend restarts).');
}
if (!process.env.ENGINE_API_KEY) {
  console.warn('ENGINE_API_KEY is not set: the engine only accepts loopback callers and callbacks are unauthenticated.');
}

const frontendPort = process.env.FRONTEND_PORT || 3000;
const corsOrigins = (process.env.CORS_ORIGINS || `http://localhost:${frontendPort},http://127.0.0.1:${frontendPort}`)
  .split(',').map((s) => s.trim()).filter(Boolean);

mongoose.connect(MONGODB_URI, { serverSelectionTimeoutMS: 8000 })
  .then(async () => {
    console.log(`Connected to MongoDB at ${MONGODB_URI.replace(/\/\/.*@/, '//****@')}`);
    await mongoose.connection.syncIndexes().catch((e) => console.error('Index sync failed:', e.message));
    await failOrphanedJobs().catch((e) => console.error('Orphaned job cleanup failed:', e.message));
  })
  .catch((err) => console.error('MongoDB connection error (is Docker/Mongo running? see README Troubleshooting):', err.message));

const app = createApp({
  authSecret,
  engineUrl: ENGINE_URL,
  engineKey: process.env.ENGINE_API_KEY || '',
  callbackSecret: process.env.ENGINE_CALLBACK_SECRET || process.env.ENGINE_API_KEY || '',
  corsOrigins,
});

const HOST = process.env.HOST || '127.0.0.1';
const server = app.listen(PORT, HOST, () => {
  console.log(`Express backend on http://${HOST}:${PORT} (AI engine expected at ${ENGINE_URL})`);
});
server.requestTimeout = 0; // SSE answers can stream for a while; per-route timeouts are enforced instead
server.headersTimeout = 30_000;
server.on('error', (err) => {
  if (err.code === 'EADDRINUSE') {
    console.error(`Port ${PORT} is already in use. Run \`npm run stop\` from the project root, or change PORT in .env.`);
  } else {
    console.error('Backend failed to start:', err.message);
  }
  process.exit(1);
});
