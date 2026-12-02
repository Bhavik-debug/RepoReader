// Small, pure formatting helpers (unit-tested in test/lib.test.mjs).

export function relativeTime(date, now = Date.now()) {
  if (!date) return null;
  const t = new Date(date).getTime();
  if (Number.isNaN(t)) return null;
  const s = Math.round((now - t) / 1000);
  if (s < 45) return 'just now';
  const units = [[60, 'minute'], [3600, 'hour'], [86400, 'day'], [2592000, 'month'], [31536000, 'year']];
  let label = `${Math.round(s / 60)} minutes`;
  for (let i = units.length - 1; i >= 0; i -= 1) {
    const [secs, name] = units[i];
    if (s >= secs) {
      const n = Math.round(s / secs);
      label = `${n} ${name}${n === 1 ? '' : 's'}`;
      break;
    }
  }
  return `${label} ago`;
}

export function duration(seconds) {
  if (seconds == null || Number.isNaN(seconds)) return null;
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds < 10 ? seconds.toFixed(1) : Math.round(seconds)} s`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return `${m} min${s ? ` ${s} s` : ''}`;
}

export function number(n) {
  return n == null ? null : new Intl.NumberFormat('en-US').format(n);
}

// "src/flask/sansio/app.py" -> { dir: "src/flask/sansio/", name: "app.py", parts: [...] }
export function splitPath(path = '') {
  const parts = path.split('/').filter(Boolean);
  const name = parts.pop() || '';
  return { dir: parts.length ? `${parts.join('/')}/` : '', name, parts: [...parts, name] };
}

export function lineRange(start, end) {
  if (!start) return '';
  return !end || end === start ? `L${start}` : `L${start}–${end}`;
}

const LANG_LABELS = {
  python: 'Python', javascript: 'JavaScript', typescript: 'TypeScript', tsx: 'TSX', json: 'JSON', yaml: 'YAML',
  markdown: 'Markdown', rst: 'reStructuredText', css: 'CSS', html: 'HTML', shell: 'Shell', go: 'Go', java: 'Java',
  rust: 'Rust', ruby: 'Ruby', toml: 'TOML', sql: 'SQL', dockerfile: 'Dockerfile', text: 'Text',
};
export function languageLabel(lang) {
  return LANG_LABELS[lang] || (lang ? lang[0].toUpperCase() + lang.slice(1) : '');
}
