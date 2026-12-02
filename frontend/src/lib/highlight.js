// Minimal, dependency-free syntax highlighter for the source viewer and answer code blocks.
// Line-based tokenizer (keywords, strings, comments, numbers, decorators) with block-comment / docstring state
// carried across lines. It is a readability aid, not a parser: unusual syntax simply renders as plain text.

const KEYWORDS = {
  python: 'and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield self',
  javascript: 'async await break case catch class const continue debugger default delete do else export extends false finally for function if import in instanceof let new null of return static super switch this throw true try typeof undefined var void while with yield require module',
};
KEYWORDS.typescript = `${KEYWORDS.javascript} interface type enum implements private public protected readonly declare namespace abstract as keyof`;
KEYWORDS.tsx = KEYWORDS.typescript;
const SETS = Object.fromEntries(Object.entries(KEYWORDS).map(([k, v]) => [k, new Set(v.split(' '))]));

export function languageFor(lang, path = '') {
  if (SETS[lang]) return lang;
  if (/\.(py)$/.test(path)) return 'python';
  if (/\.(m?jsx?|cjs)$/.test(path)) return 'javascript';
  if (/\.tsx?$/.test(path)) return 'typescript';
  if (lang === 'js' || lang === 'jsx' || lang === 'node') return 'javascript';
  if (lang === 'ts') return 'typescript';
  if (lang === 'py') return 'python';
  return null;
}

// Returns, per line, an array of [type, text] tokens. type: kw | str | com | num | dec | null.
export function highlightLines(lines, lang) {
  const l = languageFor(lang);
  if (!l) return lines.map((line) => [[null, line]]);
  const kws = SETS[l];
  const py = l === 'python';
  let block = null; // '*/' or '"""' or "'''" when inside a multi-line comment/docstring
  return lines.map((line) => {
    const out = [];
    let i = 0;
    let plain = '';
    const flush = () => { if (plain) { out.push([null, plain]); plain = ''; } };
    while (i < line.length) {
      if (block) {
        const end = line.indexOf(block, i);
        const stop = end === -1 ? line.length : end + block.length;
        flush();
        out.push([block === '*/' ? 'com' : 'str', line.slice(i, stop)]);
        if (end !== -1) block = null;
        i = stop;
        continue;
      }
      const rest = line.slice(i);
      let m;
      if ((py && rest[0] === '#') || (!py && rest.startsWith('//'))) {
        flush(); out.push(['com', rest]); break;
      }
      if (!py && rest.startsWith('/*')) { block = '*/'; flush(); out.push(['com', '/*']); i += 2; continue; }
      if (py && (rest.startsWith('"""') || rest.startsWith("'''"))) {
        const q = rest.slice(0, 3);
        const end = rest.indexOf(q, 3);
        flush();
        if (end === -1) { out.push(['str', rest]); block = q; break; }
        out.push(['str', rest.slice(0, end + 3)]); i += end + 3; continue;
      }
      if ((m = rest.match(/^(["'`])(?:\\.|(?!\1).)*\1?/))) { flush(); out.push(['str', m[0]]); i += m[0].length; continue; }
      if ((m = rest.match(/^@[A-Za-z_][\w.]*/)) && (py || /^\s*$/.test(line.slice(0, i)))) {
        flush(); out.push(['dec', m[0]]); i += m[0].length; continue;
      }
      if ((m = rest.match(/^\d[\d_.]*(?:e[+-]?\d+)?/i)) && !/[\w$]/.test(line[i - 1] || '')) {
        flush(); out.push(['num', m[0]]); i += m[0].length; continue;
      }
      if ((m = rest.match(/^[A-Za-z_$][\w$]*/))) {
        if (kws.has(m[0])) { flush(); out.push(['kw', m[0]]); } else plain += m[0];
        i += m[0].length;
        continue;
      }
      plain += line[i];
      i += 1;
    }
    flush();
    return out.length ? out : [[null, '']];
  });
}
