// End-to-end smoke test WITHOUT the browser: register -> login (JWT) -> index -> poll -> chat (SSE) -> checks.
// Usage: npm run smoke                       (defaults to https://github.com/expressjs/cors + 3 questions)
//        node scripts/smoke.js <repo-url> "question 1" "question 2"
// Requires `npm run dev` to be running. Exits non-zero if any answer has invalid citations.
const fs = require('fs');
const path = require('path');

const envPort = (fs.readFileSync(path.join(__dirname, '..', '.env'), 'utf8').match(/^PORT=(\d+)/m) || [])[1];
const B = process.env.BACKEND || `http://localhost:${envPort || 5000}`;
const REPO_URL = process.argv[2] || 'https://github.com/expressjs/cors';
const QUESTIONS = process.argv.slice(3).length ? process.argv.slice(3) : [
  'How does this library decide whether a request origin is allowed? Which function handles it?',
  'What happens on a preflight OPTIONS request, and what does the preflightContinue option do?',
  'Which function handles Stripe payment settlement?', // not in the repo: should abstain
];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const username = `e2e_${Math.random().toString(36).slice(2, 8)}`;
  const password = 'smoke-test-password';
  const post = (p, body, H) => fetch(`${B}${p}`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...H }, body: JSON.stringify(body) });
  let r = await post('/api/auth/register', { username, password });
  if (r.status !== 201) throw new Error(`register failed: ${r.status} ${await r.text()}`);
  r = await post('/api/auth/login', { username, password });
  const { token } = await r.json();
  const H = { Authorization: `Bearer ${token}` };

  r = await post('/api/repos/index', { repoUrl: REPO_URL }, H);
  let repo = await r.json();
  console.log('index ->', repo.status, repo.repoId, repo.error || '');
  if (!repo.repoId) process.exit(1);
  const t0 = Date.now();
  while (repo.status === 'INDEXING' && Date.now() - t0 < 600000) {
    await sleep(2500);
    repo = await (await fetch(`${B}/api/repos/${repo.repoId}`, { headers: H })).json();
    if (repo.progress) process.stdout.write(`\r  ${repo.progress.message || repo.progress.phase}                    `);
  }
  console.log(`\nstatus after ${((Date.now() - t0) / 1000).toFixed(0)}s: ${repo.status}, files=${repo.fileCount}, chunks=${repo.chunkCount} ${repo.errorMessage || ''}`);
  if (repo.status !== 'READY') process.exit(1);
  if (repo.indexStats) console.log('index stats:', JSON.stringify(repo.indexStats));

  r = await post('/api/chats', { repoId: repo.repoId }, H);
  const session = await r.json();
  let bad = 0;
  for (const q of QUESTIONS) {
    console.log('\n==================== Q:', q);
    const t = Date.now();
    const res = await post(`/api/chats/${session.sessionId}/query`, { question: q }, H);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = ''; let ans = ''; let cits = []; let validation = null; let err = null; let first = null; let provider = null;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const lines = buf.split('\n'); buf = lines.pop();
      for (const l of lines) {
        if (!l.startsWith('data: ')) continue;
        try {
          const d = JSON.parse(l.slice(6));
          if (d.type === 'token') { ans += d.token; if (first === null) first = Date.now() - t; }
          else if (d.type === 'citations') cits = d.citations;
          else if (d.type === 'validation') validation = d;
          else if (d.type === 'provider') provider = d;
          else if (d.type === 'error') err = d.error;
        } catch { /* partial */ }
      }
    }
    const cited = (validation?.citations || cits).filter((c) => c.cited);
    console.log(`model: ${provider?.model || '-'}${provider?.fallback ? ' (FALLBACK)' : ''}`);
    console.log(`retrieved: ${cits.map((c) => `${c.file_path}:${c.start_line}-${c.end_line}${c.symbol_name ? `(${c.symbol_name})` : ''}`).join(' | ')}`);
    console.log(`cited: ${cited.map((c) => `S${c.index} ${c.file_path}:${c.start_line}-${c.end_line}`).join(' | ') || '-'}`);
    console.log(`validation: abstained=${validation?.abstained} invalid=${JSON.stringify(validation?.invalid_markers)} unverified_paths=${JSON.stringify(validation?.unverified_paths)}`);
    console.log(`first token ${first}ms, total ${Date.now() - t}ms, ${ans.length} chars${err ? `, ERROR: ${err}` : ''}`);
    console.log(`--- answer (first 900 chars) ---\n${ans.slice(0, 900)}`);
    if (err || validation?.invalid_markers?.length) bad += 1;
  }
  const saved = await (await fetch(`${B}/api/chats/${session.sessionId}`, { headers: H })).json();
  console.log(`\nsaved messages in Mongo: ${saved.messages.length} (title: "${saved.title}")`);
  process.exit(bad ? 2 : 0);
})().catch((e) => { console.error('E2E FAILED:', e); process.exit(1); });
