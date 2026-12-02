import React from 'react';
import {
  Boxes, ChevronsUpDown, Crosshair, FolderGit2, LayoutDashboard, LogOut, MessageSquare, Plus, Server, Terminal, Trash2,
} from 'lucide-react';
import { IconButton, StatusPill, repoStatusKey } from './ui';
import { isQueryable } from '../lib/insights';

const REPO_NAV = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'ask', label: 'Ask', icon: MessageSquare, needsIndex: true },
  { id: 'architecture', label: 'Architecture', icon: Boxes, needsIndex: true },
  { id: 'impact', label: 'Impact analysis', icon: Crosshair, needsIndex: true },
];

export default function Sidebar({
  user, repos, repo, view, onNavigate, onSelectRepo, sessions, activeSessionId, onSelectSession, onNewChat,
  onDeleteSession, onLogout, open,
}) {
  const queryable = isQueryable(repo);
  const NavItem = ({ id, label, icon: Icon, disabled, badge }) => (
    <li>
      <button type="button" className={`nav-item ${view === id ? 'active' : ''}`} aria-current={view === id ? 'page' : undefined}
        disabled={disabled} onClick={() => onNavigate(id)} title={disabled ? 'Available once the repository is indexed' : undefined}>
        <Icon size={15} aria-hidden="true" /><span>{label}</span>{badge}
      </button>
    </li>
  );

  return (
    <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Navigation">
      <div className="sidebar-brand"><Terminal size={16} aria-hidden="true" /> RepoReader</div>

      <div className="switcher">
        <label className="sr-only" htmlFor="repo-switcher">Current repository</label>
        <FolderGit2 size={14} aria-hidden="true" className="switcher-icon" />
        <select id="repo-switcher" value={repo?.repoId || ''} onChange={(e) => (e.target.value ? onSelectRepo(e.target.value) : onNavigate('repos'))}>
          <option value="">{repos.length ? 'Select a repository…' : 'No repositories yet'}</option>
          {repos.map((r) => <option key={r.repoId} value={r.repoId}>{r.owner}/{r.name}</option>)}
        </select>
        <ChevronsUpDown size={14} aria-hidden="true" className="switcher-caret" />
      </div>

      <nav className="nav" aria-label="Workspace">
        <ul>
          <NavItem id="repos" label="Repositories" icon={FolderGit2} badge={<span className="nav-count">{repos.length}</span>} />
        </ul>
        {repo && (
          <>
            <div className="nav-section">
              <span className="nav-section-title">{repo.name}</span>
              <StatusPill status={repoStatusKey(repo)} compact />
            </div>
            <ul>
              {REPO_NAV.map((n) => <NavItem key={n.id} {...n} disabled={n.needsIndex && !queryable} />)}
            </ul>
          </>
        )}
      </nav>

      {repo && view === 'ask' && queryable && (
        <div className="chats">
          <div className="nav-section">
            <span className="nav-section-title">Chats</span>
            <IconButton icon={Plus} label="New chat" size={14} onClick={onNewChat} />
          </div>
          <ul className="chat-list">
            {sessions.map((s) => (
              <li key={s.sessionId} className="chat-row">
                <button type="button" className={`nav-item ${s.sessionId === activeSessionId ? 'active' : ''}`}
                  aria-current={s.sessionId === activeSessionId ? 'true' : undefined} onClick={() => onSelectSession(s.sessionId)}>
                  <span className="truncate">{s.title}</span>
                </button>
                <IconButton icon={Trash2} size={13} label="Delete chat" className="row-action" onClick={() => onDeleteSession(s)} />
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="sidebar-foot">
        <ul>
          <NavItem id="system" label="System status" icon={Server} />
        </ul>
        <div className="user-row">
          <span className="avatar" aria-hidden="true">{user.username[0].toUpperCase()}</span>
          <span className="truncate">{user.username}</span>
          <IconButton icon={LogOut} label="Sign out" size={14} onClick={onLogout} />
        </div>
      </div>
    </aside>
  );
}
