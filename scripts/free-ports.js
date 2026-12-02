// Frees the ports this project uses (PORT, PYTHON_PORT, FRONTEND_PORT from the root .env) before `npm run dev`,
// and is also what `npm run stop` runs.
//
// Only processes that look like THIS project's dev servers are killed: a stale `node server.js`,
// `python main.py` or `vite` from a previous `npm run dev` (matched by command line, since `npm run dev`
// launches them with relative paths). Anything else that happens to sit on one of the ports is reported,
// not touched, so you can change the port in .env.
const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const env = {};
try {
  for (const line of fs.readFileSync(path.join(ROOT, '.env'), 'utf8').split('\n')) {
    const m = line.match(/^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/);
    if (m && !line.trim().startsWith('#')) env[m[1]] = m[2].replace(/\s+#.*$/, '');
  }
} catch {
  // no .env yet: fall back to the defaults below
}
const ports = [env.PORT || 5000, env.PYTHON_PORT || 8000, env.FRONTEND_PORT || 3000].map(Number);
const isWin = process.platform === 'win32';

const run = (cmd) => {
  try {
    return execSync(cmd, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
  } catch {
    return '';
  }
};

// port -> Set of listening PIDs
function listeners() {
  const map = new Map();
  if (isWin) {
    for (const line of run('netstat -ano').split('\n')) { // IPv4 + IPv6 listeners
      const m = line.match(/^\s*TCP\s+\S+:(\d+)\s+\S+\s+LISTENING\s+(\d+)/);
      if (m && ports.includes(Number(m[1]))) {
        if (!map.has(Number(m[1]))) map.set(Number(m[1]), new Set());
        map.get(Number(m[1])).add(Number(m[2]));
      }
    }
  } else {
    for (const port of ports) {
      for (const pid of run(`lsof -t -iTCP:${port} -sTCP:LISTEN`).split('\n').filter(Boolean)) {
        if (!map.has(port)) map.set(port, new Set());
        map.get(port).add(Number(pid));
      }
    }
  }
  return map;
}

function describe(pid) {
  if (isWin) {
    const out = run(`powershell -NoProfile -Command "(Get-CimInstance Win32_Process -Filter 'ProcessId=${pid}' | Select-Object Name,CommandLine | ConvertTo-Json -Compress)"`);
    try {
      const j = JSON.parse(out);
      return { name: j.Name || '?', cmd: j.CommandLine || '' };
    } catch {
      return { name: '?', cmd: '' };
    }
  }
  return { name: run(`ps -o comm= -p ${pid}`).trim() || '?', cmd: run(`ps -o args= -p ${pid}`).trim() };
}

const projectKey = ROOT.toLowerCase().replace(/\\/g, '/');
// The three commands `npm run dev` starts (see the dev:* scripts in package.json)
const DEV_SIGNATURES = /(^|[\s"'\\/])(server\.js|main\.py|vite(\.js)?)(["'\s]|$)/i;
const sleep = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

// Pass 1: stop our own stale processes. Pass 2 (after they have had a moment to exit - killing one of
// them makes `concurrently -k` tear down its siblings too): report whatever is still holding a port.
const seen = new Set();
for (const [port, pids] of listeners()) {
  for (const pid of pids) {
    if (pid === process.pid || pid === 0 || seen.has(pid)) continue;
    seen.add(pid);
    const { name, cmd } = describe(pid);
    const normalized = cmd.toLowerCase().replace(/\\/g, '/');
    const ours = normalized.includes(projectKey) || (/^(node|python)/i.test(name) && DEV_SIGNATURES.test(cmd));
    if (ours) {
      console.log(`Stopping stale ${name} (PID ${pid}) on port ${port} left over from a previous run.`);
      run(isWin ? `taskkill /PID ${pid} /T /F` : `kill -9 ${pid}`);
    }
  }
}
if (seen.size) sleep(1500);

let blocked = false;
for (const [port, pids] of listeners()) {
  for (const pid of pids) {
    if (pid === process.pid || pid === 0) continue;
    const { name, cmd } = describe(pid);
    if (name === '?' && !cmd) continue; // already exiting
    blocked = true;
    console.log(`Port ${port} is used by ${name} (PID ${pid}), which is not part of this project.`);
  }
}
if (blocked) {
  console.log('Change PORT / PYTHON_PORT+PYTHON_ENGINE_URL / FRONTEND_PORT in .env, or stop that program, then run `npm run dev` again.');
  process.exit(1);
}
