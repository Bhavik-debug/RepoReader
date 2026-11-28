import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Boxes, Crosshair, GitBranch, Menu, MessageSquare, RefreshCw, RotateCcw, Trash2, XCircle } from 'lucide-react';
import { api, loadSession, saveSession, setUnauthorizedHandler } from './lib/api';
import AuthScreen from './components/AuthScreen';
import Sidebar from './components/Sidebar';
import ChatView from './components/ChatView';
import SourceViewer from './components/SourceViewer';
import ArchitectureView from './components/ArchitectureView';
import ImpactView from './components/ImpactView';
import { Dialog, EmptyState, ErrorBanner, ProgressBar, StatusBadge } from './components/common';

const TABS = [
  { id: 'chat', label: 'Ask', icon: MessageSquare },
  { id: 'architecture', label: 'Architecture', icon: Boxes },
  { id: 'impact', label: 'Impact analysis', icon: Crosshair },
];

function RepoHeader({ repo, tab, onTab, onSync, onDelete, busy }) {
  const s = repo.indexStats;
  return (
    <header className="repo-head">
      <div className="repo-title">
        <h1><span className="muted">{repo.owner} /</span> {repo.name}</h1>
        <div className="repo-meta small">
          <StatusBadge status={repo.status} />
          <span><GitBranch size={12} aria-hidden="true" /> {repo.ref || 'default branch'}</span>
          {repo.status === 'READY' && repo.fileCount != null && <span>{repo.fileCount} files · {repo.chunkCount} chunks</span>}
          {repo.status === 'READY' && s?.embeddingModel && <span className="mono" title="Embedding model used for this index">{s.embeddingModel}</span>}
          {repo.status === 'READY' && s?.mode === 'incremental' && <span title="Last sync">last sync: {s.added} added, {s.changed} changed, {s.removed} removed</span>}
          {repo.status === 'READY' && s?.redactions > 0 && <span title="Secrets detected and redacted before indexing">{s.redactions} secrets redacted</span>}
        </div>
      </div>
      <div className="repo-actions">
        {repo.status === 'READY' && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={onSync} disabled={busy} title="Fetch the latest commit and re-index only changed files">
            <RefreshCw size={12} aria-hidden="true" /> Sync
          </button>
        )}
        <button type="button" className="icon-btn" onClick={onDelete} aria-label="Delete repository index"><Trash2 size={14} /></button>
      </div>
      {repo.status === 'READY' && (
        <div className="tabs" role="tablist" aria-label="Views">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" role="tab" id={`tab-${id}`} aria-selected={tab === id} aria-controls="view"
              className={tab === id ? 'active' : ''} onClick={() => onTab(id)}>
              <Icon size={14} aria-hidden="true" /> {label}
            </button>
          ))}
        </div>
      )}
    </header>
  );
}

export default function App() {
  const [auth, setAuth] = useState(loadSession);
  const [repos, setRepos] = useState([]);
  const [activeRepoId, setActiveRepoId] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [session, setSession] = useState(null);
  const [tab, setTab] = useState('chat');
  const [source, setSource] = useState(null);
  const [impactTarget, setImpactTarget] = useState(null);
  const [indexing, setIndexing] = useState(false);
  const [indexError, setIndexError] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const creating = useRef(false);

  const repo = repos.find((r) => r.repoId === activeRepoId) || null;

  const logout = useCallback(() => {
    saveSession(null);
    setAuth(null);
    setRepos([]);
    setActiveRepoId(null);
    setSession(null);
  }, []);
  useEffect(() => setUnauthorizedHandler(logout), [logout]);

  const loadRepos = useCallback(async () => {
    try {
      setRepos(await api('/api/repos'));
      setLoadError(null);
    } catch (e) {
      setLoadError(e.message);
    }
  }, []);

  useEffect(() => { if (auth) loadRepos(); }, [auth, loadRepos]);
  useEffect(() => {
    if (!repos.some((r) => r.status === 'INDEXING')) return undefined;
    const t = setInterval(loadRepos, 2500);
    return () => clearInterval(t);
  }, [repos, loadRepos]);

  const newChat = useCallback(async (repoId) => {
    if (creating.current) return;
    creating.current = true;
    try {
      const s = await api('/api/chats', { method: 'POST', body: { repoId } });
      setSessions((prev) => [s, ...prev]);
      setSession(s);
    } catch (e) {
      setLoadError(e.message);
    } finally {
      creating.current = false;
    }
  }, []);

  const loadSessions = useCallback(async (repoId, { select = true } = {}) => {
    const list = await api(`/api/chats/repo/${repoId}`);
    setSessions(list);
    if (!select) return;
    if (list.length) setSession(await api(`/api/chats/${list[0].sessionId}`));
    else await newChat(repoId);
  }, [newChat]);

  const repoReady = repo?.status === 'READY';
  useEffect(() => {
    setSession(null);
    setSessions([]);
    setSource(null);
    if (activeRepoId && repoReady) loadSessions(activeRepoId).catch((e) => setLoadError(e.message));
  }, [activeRepoId, repoReady, loadSessions]);

  const indexRepo = async (url, githubToken) => {
    setIndexError(null);
    setIndexing(true);
    try {
      const r = await api('/api/repos/index', { method: 'POST', body: { repoUrl: url, githubToken: githubToken || undefined } });
      setRepos((prev) => [r, ...prev.filter((x) => x.repoId !== r.repoId)]);
      setActiveRepoId(r.repoId);
      setTab('chat');
      setSidebarOpen(false);
      return true;
    } catch (e) {
      setIndexError(e.message);
      return false;
    } finally {
      setIndexing(false);
    }
  };

  const syncRepo = async () => {
    if (!repo) return;
    try {
      const r = await api(`/api/repos/${repo.repoId}/sync`, { method: 'POST', body: {} });
      setRepos((prev) => prev.map((x) => (x.repoId === r.repoId ? r : x)));
    } catch (e) {
      setLoadError(e.message);
    }
  };

  const deleteRepo = async () => {
    const id = repo.repoId;
    setConfirm(null);
    try {
      await api(`/api/repos/${id}`, { method: 'DELETE' });
      setRepos((prev) => prev.filter((x) => x.repoId !== id));
      setActiveRepoId(null);
    } catch (e) {
      setLoadError(e.message);
    }
  };

  const deleteSession = async (s) => {
    setConfirm(null);
    try {
      await api(`/api/chats/${s.sessionId}`, { method: 'DELETE' });
      const rest = sessions.filter((x) => x.sessionId !== s.sessionId);
      setSessions(rest);
      if (session?.sessionId === s.sessionId) {
        if (rest.length) setSession(await api(`/api/chats/${rest[0].sessionId}`));
        else await newChat(repo.repoId);
      }
    } catch (e) {
      setLoadError(e.message);
    }
  };

  const openSource = (target, siblings) => setSource({ target, siblings: siblings || (target.index ? [target] : []) });
  const openFromChat = (c, siblings) => openSource(c, siblings);

  if (!auth) {
    return <AuthScreen onLogin={(s) => { saveSession(s); setAuth(s); }} />;
  }

  return (
    <div className="shell">
      <button type="button" className="icon-btn menu-btn" aria-label="Toggle sidebar" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen((v) => !v)}><Menu size={16} /></button>
      <Sidebar
        user={auth.user} repos={repos} activeRepoId={activeRepoId}
        onSelectRepo={(id) => { setActiveRepoId(id); setTab('chat'); setSidebarOpen(false); }}
        onIndex={indexRepo} indexing={indexing} indexError={indexError}
        sessions={sessions} activeSessionId={session?.sessionId}
        onSelectSession={async (id) => setSession(await api(`/api/chats/${id}`))}
        onNewChat={() => repo && repoReady && newChat(repo.repoId)}
        onDeleteSession={(s) => setConfirm({ kind: 'session', s })}
        onLogout={logout} open={sidebarOpen}
      />
      <main className="main" id="main">
        {loadError && <div className="pad"><ErrorBanner onRetry={loadRepos}>{loadError}</ErrorBanner></div>}
        {!repo ? (
          <EmptyState title={repos.length ? 'Select a repository' : 'Index your first repository'}>
            Paste a public GitHub URL in the sidebar. RepoReader parses the code (functions, classes, routes, models),
            builds a hybrid search index, and answers questions with citations to exact lines.
            <span className="muted small block">Privacy: when hosted inference is enabled on the server, the snippets relevant to each question
              are sent to the configured model provider (NVIDIA). Secrets and credential files are filtered out first.</span>
          </EmptyState>
        ) : (
          <>
            <RepoHeader repo={repo} tab={tab} onTab={setTab} onSync={syncRepo} busy={repo.status === 'INDEXING'}
              onDelete={() => setConfirm({ kind: 'repo' })} />
            <div id="view" className="view" role="tabpanel" aria-labelledby={`tab-${tab}`}>
              {repo.status === 'INDEXING' && (
                <EmptyState title="Indexing in progress">
                  <ProgressBar progress={repo.progress} />
                  <span className="muted small block">Downloading, filtering secrets and generated files, parsing code structure, and embedding chunks. This view unlocks automatically.</span>
                </EmptyState>
              )}
              {repo.status === 'FAILED' && (
                <EmptyState icon={<XCircle size={28} className="err" />} title="Indexing failed"
                  action={<button type="button" className="btn btn-primary" onClick={syncRepo}><RotateCcw size={14} /> Retry</button>}>
                  {repo.errorMessage || 'The engine reported an error.'}
                </EmptyState>
              )}
              {repoReady && tab === 'chat' && (
                <ChatView repo={repo} session={session} onOpenSource={openFromChat}
                  onSessionChanged={async () => {
                  const id = session?.sessionId;
                  await loadSessions(repo.repoId, { select: false }).catch(() => {});
                  if (id) api(`/api/chats/${id}`).then((s) => setSession((cur) => (cur?.sessionId === id ? s : cur))).catch(() => {});
                }} />
              )}
              {repoReady && tab === 'architecture' && (
                <ArchitectureView repoId={repo.repoId} onOpenSource={(t) => openSource(t)}
                  onImpact={(t) => { setImpactTarget(t); setTab('impact'); }} />
              )}
              {repoReady && tab === 'impact' && (
                <ImpactView repoId={repo.repoId} initialTarget={impactTarget} onOpenSource={(t) => openSource(t)} />
              )}
            </div>
          </>
        )}
      </main>
      {source && repo && (
        <SourceViewer repoId={repo.repoId} target={source.target} siblings={source.siblings}
          onNavigate={(t) => setSource((s) => ({ ...s, target: t }))} onClose={() => setSource(null)} />
      )}
      {confirm?.kind === 'repo' && (
        <Dialog title="Delete repository index?" onClose={() => setConfirm(null)}
          actions={<><button type="button" className="btn btn-ghost" onClick={() => setConfirm(null)}>Cancel</button>
            <button type="button" className="btn btn-danger" onClick={deleteRepo}>Delete</button></>}>
          This removes the vectors, parsed structure, stored source copy and all chats for <strong>{repo.owner}/{repo.name}</strong>.
        </Dialog>
      )}
      {confirm?.kind === 'session' && (
        <Dialog title="Delete chat?" onClose={() => setConfirm(null)}
          actions={<><button type="button" className="btn btn-ghost" onClick={() => setConfirm(null)}>Cancel</button>
            <button type="button" className="btn btn-danger" onClick={() => deleteSession(confirm.s)}>Delete</button></>}>
          “{confirm.s.title}” will be permanently deleted.
        </Dialog>
      )}
    </div>
  );
}
