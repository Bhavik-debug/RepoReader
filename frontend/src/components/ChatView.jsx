import React, { useEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { AlertTriangle, ArrowUp, FileCode2, Info, Square } from 'lucide-react';
import { api } from '../lib/api';
import { readSSE } from '../lib/sse';
import { citationLabel, linkifyMarkers, partitionCitations, splitAbstention, validationWarnings } from '../lib/answer';
import { EmptyState, Spinner } from './common';

const EXAMPLES = [
  'Where is authentication implemented?',
  'How does the frontend call the backend API?',
  'Which files should I read to change how data is stored?',
];

function CitationChip({ c, onOpen, dim }) {
  return (
    <button type="button" className={`chip ${dim ? 'chip-dim' : ''}`} onClick={() => onOpen(c)}
      title={`Open ${citationLabel(c)}`}>
      <span className="chip-marker">S{c.index}</span>
      <FileCode2 size={12} aria-hidden="true" />
      <span className="mono">{citationLabel(c)}</span>
      {c.symbol_name && <span className="chip-symbol">{c.symbol_name}</span>}
    </button>
  );
}

function AssistantMessage({ m, onOpen: openOne }) {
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
      if (href?.startsWith('#cite-invalid-')) {
        return <span className="marker marker-invalid" title="Not a retrieved source">{children}</span>;
      }
      if (href?.startsWith('#cite-')) {
        const c = byIndex.get(parseInt(href.slice(6), 10));
        return (
          <button type="button" className="marker" onClick={() => c && onOpen(c)} aria-label={c ? `Source ${citationLabel(c)}` : 'source'}>
            {children}
          </button>
        );
      }
      return <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
    },
  };

  return (
    <article className="msg msg-assistant" aria-label="Answer">
      {abstained && (
        <div className="callout callout-info"><Info size={14} aria-hidden="true" />
          <strong>Not enough evidence in the indexed code to answer this.</strong>
        </div>
      )}
      <div className="markdown">
        <ReactMarkdown components={components}>{text || (m.isStreaming ? '' : '_No answer._')}</ReactMarkdown>
        {m.isStreaming && <Spinner size={12} label={m.content ? undefined : m.phase || 'Searching the codebase…'} />}
      </div>
      {m.provider?.fallback && <p className="muted small">Answered by fallback model <span className="mono">{m.provider.model}</span> (primary model unavailable).</p>}
      {warnings.length > 0 && (
        <div className="callout callout-warn" role="note">
          <AlertTriangle size={14} aria-hidden="true" />
          <ul>{warnings.map((w) => <li key={w}><ReactMarkdown>{w}</ReactMarkdown></li>)}</ul>
        </div>
      )}
      {citations.length > 0 && !m.isStreaming && (
        <div className="sources">
          {cited.length > 0 && (
            <>
              <h4>Sources cited</h4>
              <div className="chips">{cited.map((c) => <CitationChip key={c.index} c={c} onOpen={onOpen} />)}</div>
            </>
          )}
          {other.length > 0 && (
            <>
              <button type="button" className="link small" aria-expanded={showOther} onClick={() => setShowOther((v) => !v)}>
                {showOther ? 'Hide' : 'Show'} {other.length} other retrieved {other.length === 1 ? 'snippet' : 'snippets'}
              </button>
              {showOther && <div className="chips">{other.map((c) => <CitationChip key={c.index} c={c} onOpen={onOpen} dim />)}</div>}
            </>
          )}
        </div>
      )}
    </article>
  );
}

export default function ChatView({ repo, session, onSessionChanged, onOpenSource }) {
  const [messages, setMessages] = useState(session?.messages || []);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const abortRef = useRef(null);
  const listRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => { setMessages(session?.messages || []); }, [session?.sessionId, session?.messages]);
  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages]);
  useEffect(() => () => abortRef.current?.abort(), []);

  const updateLast = (fn) => setMessages((prev) => {
    const next = prev.slice();
    next[next.length - 1] = fn({ ...next[next.length - 1] });
    return next;
  });

  const ask = async (question) => {
    if (!question.trim() || streaming || !session) return;
    setInput('');
    setStreaming(true);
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
        if (ev.type === 'citations') updateLast((m) => ({ ...m, citations: ev.citations, phase: 'Writing the answer…' }));
        else if (ev.type === 'token') updateLast((m) => ({ ...m, content: m.content + ev.token }));
        else if (ev.type === 'provider') updateLast((m) => ({ ...m, provider: { model: ev.model, fallback: ev.fallback } }));
        else if (ev.type === 'validation') updateLast((m) => ({ ...m, validation: ev, citations: ev.citations || m.citations }));
        else if (ev.type === 'error') throw new Error(ev.error);
      }
      updateLast((m) => ({ ...m, isStreaming: false }));
    } catch (err) {
      if (err.name === 'AbortError') updateLast((m) => ({ ...m, isStreaming: false, content: `${m.content}\n\n_Stopped._` }));
      else updateLast((m) => ({ ...m, isStreaming: false, content: `❌ ${err.message}`, error: true }));
    } finally {
      setStreaming(false);
      abortRef.current = null;
      onSessionChanged?.();
      inputRef.current?.focus();
    }
  };

  if (!session) return <EmptyState title="Preparing chat…"><Spinner /></EmptyState>;

  return (
    <section className="chat" aria-label="Chat">
      <div className="chat-scroll" ref={listRef} aria-live="polite">
        {messages.length === 0 ? (
          <EmptyState title={`Ask about ${repo.owner}/${repo.name}`}>
            Answers cite the exact files and lines they are based on. Click a source to open it.
            <span className="examples">
              {EXAMPLES.map((q) => <button key={q} type="button" className="btn btn-ghost btn-sm" onClick={() => ask(q)}>{q}</button>)}
            </span>
          </EmptyState>
        ) : (
          messages.map((m, i) => (m.role === 'user'
            // eslint-disable-next-line react/no-array-index-key
            ? <div key={i} className="msg msg-user"><p>{m.content}</p></div>
            // eslint-disable-next-line react/no-array-index-key
            : <AssistantMessage key={i} m={m} onOpen={onOpenSource} />))
        )}
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); ask(input); }}>
        <label className="sr-only" htmlFor="question">Question</label>
        <textarea id="question" ref={inputRef} rows={2} value={input} maxLength={2000} disabled={streaming}
          placeholder="Ask about this codebase (Enter to send, Shift+Enter for a new line)"
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(input); } }} />
        {streaming ? (
          <button type="button" className="btn btn-icon" onClick={() => abortRef.current?.abort()} aria-label="Stop generating"><Square size={14} /></button>
        ) : (
          <button type="submit" className="btn btn-primary btn-icon" disabled={!input.trim()} aria-label="Send question"><ArrowUp size={16} /></button>
        )}
      </form>
    </section>
  );
}
