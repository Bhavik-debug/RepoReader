import React, { useState } from 'react';
import { LogOut, MessageSquare, Plus, Search, Terminal, Trash2 } from 'lucide-react';
import { StatusBadge } from './common';

export default function Sidebar({
  user, repos, activeRepoId, onSelectRepo, onIndex, indexing, indexError,
  sessions, activeSessionId, onSelectSession, onNewChat, onDeleteSession, onLogout, open,
}) {
  const [url, setUrl] = useState('');
  const [token, setToken] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [filter, setFilter] = useState('');

  const submit = async (e) => {
    e.preventDefault();
    if (await onIndex(url.trim(), token)) {
      setUrl('');
      setToken('');
    }
  };
  const shown = repos.filter((r) => `${r.owner}/${r.name}`.toLowerCase().includes(filter.toLowerCase()));

  return (
    <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Repositories and chats">
      <div className="sidebar-top">
        <div className="brand"><Terminal size={16} aria-hidden="true" /> RepoReader</div>
      </div>

      <form className="index-form" onSubmit={submit} aria-label="Index a repository">
        <label className="field">
          <span>GitHub repository</span>
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/owner/repo"
            spellCheck={false} autoComplete="off" required />
        </label>
        {showToken ? (
          <label className="field">
            <span>Access token (private repos)</span>
            <input type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" placeholder="ghp_…" />
          </label>
        ) : (
          <button type="button" className="link" onClick={() => setShowToken(true)}>Private repository? Add a token</button>
        )}
        <button type="submit" className="btn btn-primary btn-block" disabled={indexing || !url.trim()}>
          <Plus size={14} aria-hidden="true" /> {indexing ? 'Starting…' : 'Index repository'}
        </button>
        {indexError && <div className="banner banner-err" role="alert">{indexError}</div>}
      </form>

      <nav className="sidebar-section" aria-label="Indexed repositories">
        <div className="section-head">
          <h3>Repositories</h3>
          {repos.length > 4 && (
            <label className="mini-search">
              <Search size={12} aria-hidden="true" />
              <input aria-label="Filter repositories" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter" />
            </label>
          )}
        </div>
        {shown.length === 0 ? (
          <p className="muted small pad">{repos.length ? 'No matches.' : 'Nothing indexed yet.'}</p>
        ) : (
          <ul className="list">
            {shown.map((r) => (
              <li key={r.repoId}>
                <button type="button" className={`list-item ${r.repoId === activeRepoId ? 'active' : ''}`}
                  aria-current={r.repoId === activeRepoId ? 'true' : undefined} onClick={() => onSelectRepo(r.repoId)}>
                  <span className="list-title">{r.owner}/<strong>{r.name}</strong></span>
                  <StatusBadge status={r.status} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </nav>

      {activeRepoId && (
        <nav className="sidebar-section grow" aria-label="Chat sessions">
          <div className="section-head">
            <h3>Chats</h3>
            <button type="button" className="btn btn-ghost btn-sm" onClick={onNewChat}><Plus size={12} aria-hidden="true" /> New</button>
          </div>
          <ul className="list">
            {sessions.map((s) => (
              <li key={s.sessionId} className="row-actions">
                <button type="button" className={`list-item ${s.sessionId === activeSessionId ? 'active' : ''}`}
                  onClick={() => onSelectSession(s.sessionId)} aria-current={s.sessionId === activeSessionId ? 'true' : undefined}>
                  <MessageSquare size={12} aria-hidden="true" /><span className="list-title">{s.title}</span>
                </button>
                <button type="button" className="icon-btn" aria-label={`Delete chat ${s.title}`} onClick={() => onDeleteSession(s)}>
                  <Trash2 size={12} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </nav>
      )}

      <div className="sidebar-foot">
        <span className="muted small">{user.username}</span>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onLogout}><LogOut size={12} aria-hidden="true" /> Sign out</button>
      </div>
    </aside>
  );
}
