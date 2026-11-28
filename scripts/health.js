// Pre-demo health check: verifies Docker DBs, the Python engine, the Express backend and the LLM key.
// Usage: npm run health   (run while `npm run dev` is up)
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
const ENGINE = env.PYTHON_ENGINE_URL || `http://localhost:${env.PYTHON_PORT || 8000}`;
const QDRANT = env.QDRANT_HOST || 'http://localhost:6333';
const FRONTEND = `http://localhost:${env.FRONTEND_PORT || 3000}`;

async function check(name, fn) {
  try {
    const detail = await fn();
    console.log(`OK  ${name}${detail ? ' - ' + detail : ''}`);
    return true;
  } catch (e) {
    const why = e.name === 'TimeoutError' || /abort/i.test(e.message) ? 'timed out (no internet / provider unreachable right now?)' : e.message;
    console.log(`X   ${name} - ${why}`);
    return false;
  }
}
const get = async (url, ms = 8000) => {
  const r = await fetch(url, { signal: AbortSignal.timeout(ms) });
  return r;
};

(async () => {
  let ok = true;
  ok &= await check(`Qdrant (${QDRANT})`, async () => {
    if (QDRANT === ':memory:') return 'in-memory mode';
    const r = await get(`${QDRANT}/collections`);
    const j = await r.json();
    return `${j.result.collections.length} collections`;
  });
  ok &= await check(`Python engine (${ENGINE})`, async () => {
    const r = await get(`${ENGINE}/health`);
    const j = await r.json();
    if (j.status !== 'ok') throw new Error(JSON.stringify(j));
    return `embeddings=${j.embedding_loaded}, reranker=${j.reranker_loaded}, llm=${j.llm_model}`;
  });
  ok &= await check(`Express backend (http://localhost:${PORT})`, async () => {
    const r = await get(`http://localhost:${PORT}/health`);
    const j = await r.json();
    if (j.status !== 'ok') throw new Error(JSON.stringify(j));
    return `mongo=${j.mongo}, engine reachable=${j.engine.reachable}`;
  });
  ok &= await check(`Frontend (${FRONTEND})`, async () => {
    const r = await get(FRONTEND);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return 'serving';
  });
  ok &= await check(`LLM API (${env.LLM_API_BASE_URL} / ${env.LLM_MODEL})`, async () => {
    if (!env.LLM_API_KEY) throw new Error('LLM_API_KEY is empty in .env');
    const r = await fetch(`${env.LLM_API_BASE_URL}/chat/completions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${env.LLM_API_KEY}` },
      body: JSON.stringify({ model: env.LLM_MODEL, messages: [{ role: 'user', content: 'Reply with the single word: ready' }], max_tokens: 5, temperature: 0, chat_template_kwargs: { enable_thinking: false } }),
      signal: AbortSignal.timeout(30000),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}: ${(await r.text()).slice(0, 200)}`);
    const j = await r.json();
    return `replied "${(j.choices?.[0]?.message?.content || '').trim().slice(0, 30)}"`;
  });
  console.log(ok ? '\nALL GOOD - ready to demo.' : '\nSomething is down - see README "Troubleshooting".');
  process.exit(ok ? 0 : 1);
})();
