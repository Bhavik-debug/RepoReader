// Pre-demo health check: Qdrant, Python engine (incl. live provider reachability), Express backend, frontend.
// Usage: npm run health   (while `npm run dev` is up). Never prints secrets.
const fs = require('fs');
const path = require('path');

const env = {};
try {
  for (const line of fs.readFileSync(path.join(__dirname, '..', '.env'), 'utf8').split('\n')) {
    const m = line.match(/^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/);
    if (m && !line.trim().startsWith('#')) env[m[1]] = m[2].replace(/\s+#.*$/, '');
  }
} catch {
  console.log('X  .env not found in project root (copy .env.example to .env)');
  process.exit(1);
}

const PORT = env.PORT || 5000;
const ENGINE = env.PYTHON_ENGINE_URL || `http://127.0.0.1:${env.PYTHON_PORT || 8000}`;
const QDRANT = env.QDRANT_HOST || 'http://localhost:6333';
const FRONTEND = `http://localhost:${env.FRONTEND_PORT || 3000}`;

async function check(name, fn) {
  try {
    const detail = await fn();
    console.log(`OK  ${name}${detail ? ` - ${detail}` : ''}`);
    return true;
  } catch (e) {
    const why = e.name === 'TimeoutError' || /abort/i.test(e.message) ? 'timed out' : e.message;
    console.log(`X   ${name} - ${why}`);
    return false;
  }
}
const get = (url, ms = 8000, headers = {}) => fetch(url, { signal: AbortSignal.timeout(ms), headers });

(async () => {
  let ok = true;
  ok &= await check(`Qdrant (${QDRANT})`, async () => {
    if (QDRANT === ':memory:') return 'in-memory mode (index lost on restart)';
    const j = await (await get(`${QDRANT}/collections`)).json();
    return `${j.result.collections.length} collections`;
  });
  let engineHealth;
  ok &= await check(`Python engine (${ENGINE})`, async () => {
    const r = await get(`${ENGINE}/health?probe=true`, 60000, env.ENGINE_API_KEY ? { 'X-Engine-Key': env.ENGINE_API_KEY } : {});
    engineHealth = await r.json();
    if (engineHealth.status !== 'ok') throw new Error(`${engineHealth.status}: ${JSON.stringify(engineHealth.provider_errors)}`);
    const p = engineHealth.providers;
    return `llm=${p.llm.model} (fallback ${p.llm_fallback?.model || 'none'}), embedding=${p.embedding.provider}:${p.embedding.model}, rerank=${p.rerank.provider}:${p.rerank.model}`;
  });
  if (engineHealth?.reachability) {
    for (const [name, r] of Object.entries(engineHealth.reachability)) {
      ok &= await check(`  provider ${name}`, async () => {
        if (!r.reachable) throw new Error(`unreachable (${r.error})`);
        return `${r.latency_ms} ms`;
      });
    }
  }
  if (engineHealth) console.log(`    privacy: ${engineHealth.privacy}`);
  ok &= await check(`Express backend (http://localhost:${PORT})`, async () => {
    const j = await (await get(`http://localhost:${PORT}/health`)).json();
    if (j.status !== 'ok') throw new Error(JSON.stringify({ mongo: j.mongo, engine: j.engine.reachable }));
    return `mongo=${j.mongo}, engine reachable=${j.engine.reachable}`;
  });
  ok &= await check(`Frontend (${FRONTEND})`, async () => {
    const r = await get(FRONTEND);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return 'serving';
  });
  console.log(ok ? '\nALL GOOD - ready to demo.' : '\nSomething is down - see README "Troubleshooting".');
  process.exitCode = ok ? 0 : 1; // not process.exit(): pending abort timers trip a libuv assertion on Windows
})();
