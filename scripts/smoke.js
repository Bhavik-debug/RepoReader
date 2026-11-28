// Smoke test of the full pipeline WITHOUT the browser: register -> index repo -> poll -> chat -> 3 RAG questions (SSE).
// Usage: npm run smoke            (defaults to https://github.com/expressjs/cors and 3 built-in questions)
//        node scripts/smoke.js https://github.com/owner/repo "question 1" "question 2"
// Requires `npm run dev` to be running. Reads the backend port from the root .env.
const fs = require('fs'), path = require('path');
const envPort = (fs.readFileSync(path.join(__dirname, '..', '.env'), 'utf8').match(/^PORT=(\d+)/m) || [])[1];
const B = process.env.BACKEND || `http://localhost:${envPort || 5000}`;
const REPO_URL = process.argv[2] || 'https://github.com/expressjs/cors';
const QUESTIONS = process.argv.slice(3).length ? process.argv.slice(3) : [
  'How does this library decide whether a request origin is allowed? Which function handles it?',
  'What happens on a preflight OPTIONS request, and what does the preflightContinue option do?',
  'What does the test suite check regarding the credentials option?',
];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const username = 'e2e_' + Math.random().toString(36).slice(2, 8);
  let r = await fetch(`${B}/api/auth/register`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password: 'demo1234' }) });
  const { user } = await r.json();
  console.log('user', user);
  const H = { 'Content-Type': 'application/json', 'x-user-id': user.id };

  r = await fetch(`${B}/api/repos/index`, { method: 'POST', headers: H, body: JSON.stringify({ repoUrl: REPO_URL }) });
  let repo = await r.json();
  console.log('index ->', repo.status, repo.repoId, repo.error || '');
  if (!repo.repoId) process.exit(1);
  const t0 = Date.now();
  while (repo.status === 'INDEXING' && Date.now() - t0 < 300000) {
    await sleep(3000);
    repo = await (await fetch(`${B}/api/repos/${repo.repoId}`, { headers: H })).json();
  }
  console.log(`status after ${((Date.now() - t0) / 1000).toFixed(0)}s:`, repo.status, 'chunks:', repo.chunkCount, repo.errorMessage || '');
  if (repo.status !== 'READY') process.exit(1);

  r = await fetch(`${B}/api/chats`, { method: 'POST', headers: H, body: JSON.stringify({ repoId: repo.repoId }) });
  const session = await r.json();

  for (const q of QUESTIONS) {
    console.log('\n==================== Q:', q);
    const t = Date.now();
    const res = await fetch(`${B}/api/chats/${session.sessionId}/query`, { method: 'POST', headers: H, body: JSON.stringify({ question: q }) });
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = '', ans = '', cits = [], err = null, first = null;
    while (true) {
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
          else if (d.type === 'error') err = d.error;
        } catch {}
      }
    }
    console.log(`citations: ${cits.map((c) => `${c.file_path}:${c.start_line}-${c.end_line}`).join(' | ')}`);
    console.log(`first token ${first}ms, total ${Date.now() - t}ms, ${ans.length} chars${err ? ', ERROR: ' + err : ''}`);
    console.log('--- answer (first 1200 chars) ---\n' + ans.slice(0, 1200));
  }

  // verify persisted history
  const saved = await (await fetch(`${B}/api/chats/${session.sessionId}`, { headers: H })).json();
  console.log(`\nsaved messages in Mongo: ${saved.messages.length} (title: "${saved.title}")`);
})().catch((e) => { console.error('E2E FAILED:', e); process.exit(1); });
