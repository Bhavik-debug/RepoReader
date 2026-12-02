import React, { useEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { AlertTriangle, ArrowUp, FileCode2, Info, MessageSquare, Square } from 'lucide-react';
import { api } from '../lib/api';
import { readSSE } from '../lib/sse';
import { linkifyMarkers, partitionCitations, splitAbstention, validationWarnings } from '../lib/answer';
import { highlightLines } from '../lib/highlight';
import { lineRange, splitPath } from '../lib/format';
import { CopyButton, EmptyState, FilePath, IconButton, Kbd, Spinner } from './ui';

const EXAMPLES = [
  'Where is authentication implemented?',
  'How does the frontend call the backend API?',
  'Which files should I read to change how data is stored?',
];

export function Highlighted({ lines, lang }) {
  const toks = useMemo(() => highlightLines(lines, lang), [lines, lang]);
  return toks.map((line, i) => (
    // eslint-disable-next-line react/no-array-index-key
    <span key={i} className="code-row">{line.map(([t, s], j) => (t ? <span key={j} className={`tk-${t}`}>{s}</span> : s))}{'\n'}</span>
  ));
}

function CodeBlock({ children }) {
  const child = React.Children.toArray(children)[0];
  const cls = child?.props?.className || '';
  const lang = (cls.match(/language-([\w-]+)/) || [])[1] || '';
  const text = String(child?.props?.children ?? '').replace(/\n$/, '');
  return (
    <div className="codeblock">
      <div className="codeblock-head"><span>{lang || 'code'}</span><CopyButton text={text} iconOnly label="Copy code" /></div>
      <pre><code><Highlighted lines={text.split('\n')} lang={lang} /></code></pre>
    </div>
  );
}

// Inline reference to a backend-validated source: file name + line range (never text from the model).
function CitationRef({ c, onOpen }) {
  const { name } = splitPath(c.file_path);
  return (
    <button type="button" className="ref" onClick={() => onOpen(c)} title={`${c.file_path} ${lineRange(c.start_line, c.end_line)}${c.symbol_name ? ` · ${c.symbol_name}` : ''}`}>
      <FileCode2 size={11} aria-hidden="true" />{name}<span className="ref-lines">{lineRange(c.start_line, c.end_line)}</span>
    </button>
  );
}

function SourceRow({ c, onOpen, dim }) {
  return (
    <li>
      <button type="button" className={`source-row ${dim ? 'dim' : ''}`} onClick={() => onOpen(c)}>
        <span className="source-index">{c.index}</span>
        <FilePath path={c.file_path} lines={lineRange(c.start_line, c.end_line)} />
        {c.symbol_name && <span className="source-symbol mono">{c.symbol_name}</span>}
      </button>
    </li>
  );
}

function Answer({ m, onOpen: openOne }) {
  const citations = m.citations || [];
  const onOpen = (c) => openOne(c, citations);
  const { abstained, body } = splitAbstention(m.content);
  const text = useMemo(() => linkifyMarkers(body, citations.length), [body, citations.length]);
  const { cited, other } = partitionCitations(citations, m.validation);
  const warnings = validationWarnings(m.validation);
  const [showOther, setShowOther] = useState(false);
  const byIndex = new Map(citations.map((c) => [c.index, c]));

  const components = {
    a: ({ href, children }) => {
      if (href?.startsWith('#cite-invalid-')) return <span className="ref ref-invalid" title="Not one of the retrieved sources">unverified source</span>;
      if (href?.startsWith('#cite-')) {
        const c = byIndex.get(parseInt(href.slice(6), 10));
        return c ? <CitationRef c={c} onOpen={onOpen} /> : <span className="ref">{children}</span>;
      }
      return <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
    },
    pre: CodeBlock,
  };
  const phase = !m.isStreaming ? null : m.content ? null : (citations.length ? 'Writing the answer…' : 'Searching the codebase…');

  return (
    <article className="turn-answer" aria-label="Answer" aria-busy={m.isStreaming || undefined}>
      {abstained && (
        <div className="notice notice-info"><Info size={16} aria-hidden="true" />
          <div className="notice-body"><strong>Not enough evidence in the indexed code</strong><div>The retrieved sources do not answer this question, so RepoReader is not guessing.</div></div>
        </div>
      )}
      {phase && <Spinner label={phase} />}
      <div className="markdown">
        <ReactMarkdown components={components}>{text}</ReactMarkdown>
        {m.isStreaming && m.content && <span className="caret" aria-hidden="true" />}
      </div>
      {m.provider?.fallback && <p className="muted small">Answered by the fallback model <span className="mono">{m.provider.model}</span>; the primary model was unavailable.</p>}
      {warnings.length > 0 && (
        <div className="notice notice-warn" role="note"><AlertTriangle size={16} aria-hidden="true" />
          <ul className="notice-body">{warnings.map((w) => <li key={w}><ReactMarkdown>{w}</ReactMarkdown></li>)}</ul>
        </div>
      )}
      {!m.isStreaming && citations.length > 0 && (
        <div className="sources">
          {cited.length > 0 && (
            <>
              <h3>Sources</h3>
              <ol className="source-list">{cited.map((c) => <SourceRow key={c.index} c={c} onOpen={onOpen} />)}</ol>
            </>
          )}
          {other.length > 0 && (
            <>
              <button type="button" className="link small" aria-expanded={showOther} onClick={() => setShowOther((v) => !v)}>
                {showOther ? 'Hide' : 'Show'} {other.length} retrieved but not cited
              </button>
              {showOther && <ol className="source-list">{other.map((c) => <SourceRow key={c.index} c={c} onOpen={onOpen} dim />)}</ol>}
            </>
          )}
        </div>
      )}
      {!m.isStreaming && m.content && !m.error && (
        <div className="turn-actions"><CopyButton text={m.content} label="Copy answer" /></div>
      )}
    </article>
  );
}

export default function ChatView({ repo, session, onSessionChanged, onOpenSource, initialQuestion, onConsumeInitial }) {
  const [messages, setMessages] = useState(session?.messages || []);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const abortRef = useRef(null);
  const listRef = useRef(null);
  const inputRef = useRef(null);
  const stick = useRef(true);

  useEffect(() => { setMessages(session?.messages || []); }, [session?.sessionId, session?.messages]);
  useEffect(() => {
    const el = listRef.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [messages]);
  useEffect(() => () => abortRef.current?.abort(), []);
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [input]);

  const updateLast = (fn) => setMessages((prev) => {
    const next = prev.slice();
    next[next.length - 1] = fn({ ...next[next.length - 1] });
    return next;
  });

  const ask = async (question) => {
    if (!question.trim() || streaming || !session) return;
    setInput('');
    setStreaming(true);
    stick.current = true;
    setMessages((prev) => [...prev, { role: 'user', content: question },
      { role: 'assistant', content: '', citations: [], isStreaming: true }]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const res = await api(`/api/chats/${session.sessionId}/query`, { method: 'POST', body: { question }, raw: true, signal: controller.signal });
      if (!res.ok) {
        let msg = `Request failed (HTTP ${res.status})`;
        try { msg = (await res.json()).error || msg; } catch { /* ignore */ }
        throw new Error(msg);
      }
      for await (const ev of readSSE(res)) {
        if (ev.type === 'citations') updateLast((m) => ({ ...m, citations: ev.citations }));
        else if (ev.type === 'token') updateLast((m) => ({ ...m, content: m.content + ev.token }));
        else if (ev.type === 'provider') updateLast((m) => ({ ...m, provider: { model: ev.model, fallback: ev.fallback } }));
        else if (ev.type === 'validation') updateLast((m) => ({ ...m, validation: ev, citations: ev.citations || m.citations }));
        else if (ev.type === 'error') throw new Error(ev.error);
      }
      updateLast((m) => ({ ...m, isStreaming: false }));
    } catch (err) {
      if (err.name === 'AbortError') updateLast((m) => ({ ...m, isStreaming: false, content: `${m.content}\n\n_Stopped._` }));
      else updateLast((m) => ({ ...m, isStreaming: false, content: `**Could not answer:** ${err.message}`, error: true }));
    } finally {
      setStreaming(false);
      abortRef.current = null;
      onSessionChanged?.();
      inputRef.current?.focus();
    }
  };

  // Send a question handed over from another view exactly once. Scheduling + cancelling in the cleanup keeps
  // this idempotent when React re-runs effects (StrictMode double-mount, fast re-renders).
  useEffect(() => {
    if (!initialQuestion || !session || streaming) return undefined;
    const t = setTimeout(() => {
      onConsumeInitial?.();
      ask(initialQuestion);
    }, 0);
    return () => clearTimeout(t);
  }, [initialQuestion, session]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!session) return <div className="page"><Spinner label="Opening chat…" /></div>;

  const turns = [];
  for (let i = 0; i < messages.length; i += 1) {
    if (messages[i].role === 'user') turns.push({ q: messages[i], a: messages[i + 1]?.role === 'assistant' ? messages[i + 1] : null, key: i });
  }

  return (
    <section className="chat" aria-label="Ask the repository">
      <div className="chat-scroll" ref={listRef} onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
      }}>
        <div className="chat-inner" aria-live="polite">
          {turns.length === 0 ? (
            <EmptyState icon={MessageSquare} title={`Ask about ${repo.owner}/${repo.name}`}>
              <p>Answers cite the exact files and lines they are based on, and say so when the code does not contain the answer.</p>
              <div className="examples">
                {EXAMPLES.map((q) => <button key={q} type="button" className="quick-item" onClick={() => ask(q)}><MessageSquare size={14} aria-hidden="true" /><span>{q}</span></button>)}
              </div>
            </EmptyState>
          ) : turns.map((t) => (
            <div key={t.key} className="turn">
              <h2 className="turn-question">{t.q.content}</h2>
              {t.a && <Answer m={t.a} onOpen={onOpenSource} />}
            </div>
          ))}
        </div>
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); ask(input); }}>
        <div className="composer-box">
          <label className="sr-only" htmlFor="question">Question</label>
          <textarea id="question" ref={inputRef} rows={1} value={input} maxLength={2000} disabled={streaming}
            placeholder={`Ask about ${repo.name}…`}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(input); } }} />
          {streaming ? (
            <IconButton icon={Square} label="Stop generating" className="composer-send" onClick={() => abortRef.current?.abort()} />
          ) : (
            <IconButton icon={ArrowUp} label="Send question" className="composer-send primary" disabled={!input.trim()} onClick={() => ask(input)} />
          )}
        </div>
        <div className="composer-hint">
          <span><Kbd>Enter</Kbd> to send · <Kbd>Shift</Kbd>+<Kbd>Enter</Kbd> for a new line</span>
          {input.length > 1600 && <span className={input.length >= 2000 ? 'err' : ''}>{input.length}/2000</span>}
        </div>
      </form>
    </section>
  );
}
