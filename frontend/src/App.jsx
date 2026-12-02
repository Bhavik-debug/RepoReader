import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Menu, RefreshCw } from 'lucide-react';
import { api, loadSession, saveSession, setUnauthorizedHandler } from './lib/api';
import { isQueryable, repoHealth } from './lib/insights';
import AuthScreen from './components/AuthScreen';
import Sidebar from './components/Sidebar';
import RepositoriesView from './components/RepositoriesView';
import OverviewView from './components/OverviewView';
import ChatView from './components/ChatView';
import SourceViewer from './components/SourceViewer';
import ArchitectureView from './components/ArchitectureView';
import ImpactView from './components/ImpactView';
import SystemView from './components/SystemView';
import IndexProgress from './components/IndexProgress';
import { Button, Dialog, IconButton, Notice, ToastProvider, useToast } from './components/ui';

const REPO_VIEWS = new Set(['overview', 'ask', 'architecture', 'impact']);

// #/repos | #/system | #/repo/<repoId>/<view>
function parseHash() {
  const parts = window.location.hash.replace(/^#\/?/, '').split('/');
  if (parts[0] === 'repo' && parts[1]) return { repoId: decodeURIComponent(parts[1]), view: REPO_VIEWS.has(parts[2]) ? parts[2] : 'overview' };
  if (parts[0] === 'system') return { repoId: null, view: 'system' };
  return { repoId: null, view: 'repos' };
}

function Workspace({ auth, onLogout }) {
  const toast = useToast();
  const initial = parseHash();
  const [repos, setRepos] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [repoId, setRepoId] = useState(initial.repoId);
  const [view, setView] = useState(initial.view);
  const [sessions, setSessions] = useState([]);
  const [session, setSession] = useState(null);
  const [source, setSource] = useState(null);
  const [impactTarget, setImpactTarget] = useState(null);
  const [pendingQuestion, setPendingQuestion] = useState(null);
  const [indexStatus, setIndexStatus] = useState(null);
  const [indexing, setIndexing] = useState(false);
  const [indexError, setIndexError] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [navOpen, setNavOpen] = useState(false);
  const creating = useRef(false);

  const repo = repos.find((r) => r.repoId === repoId) || null;
  const queryable = isQueryable(repo);

  // URL <-> state
  useEffect(() => {
    if (!loaded) return;
    const hash = repo ? `#/repo/${encodeURIComponent(repo.repoId)}/${view}` : view === 'system' ? '#/system' : '#/repos';
    if (window.location.hash !== hash) window.history.pushState(null, '', hash);
  }, [repo, view, loaded]);
  useEffect(() => {
    const onPop = () => { const h = parseHash(); setRepoId(h.repoId); setView(h.view); };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const loadRepos = useCallback(async () => {
    try {
      setRepos(await api('/api/repos'));
    } catch (e) {
      toast.push({ tone: 'err', text: e.message });
    } finally {
      setLoaded(true);
    }
  }, [toast]);
  useEffect(() => { loadRepos(); }, [loadRepos]);
  useEffect(() => {
    if (!repos.some((r) => r.status === 'INDEXING')) return undefined;
    const t = setInterval(loadRepos, 2000);
    return () => clearInterval(t);
  }, [repos, loadRepos]);
  // tell the user once when a repo they were watching finishes
  const prevStatus = useRef({});
  useEffect(() => {
    for (const r of repos) {
      const was = prevStatus.current[r.repoId];
      if (was === 'INDEXING' && r.status === 'READY') toast.push({ tone: 'ok', text: `${r.owner}/${r.name} is indexed.` });
      if (was === 'INDEXING' && r.status === 'FAILED') toast.push({ tone: 'err', text: `Indexing ${r.owner}/${r.name} failed.` });
      prevStatus.current[r.repoId] = r.status;
    }
  }, [repos, toast]);

  useEffect(() => {
    setIndexStatus(null);
    if (!repo || repo.status === 'INDEXING' || !repo.indexedAt) return;
    api(`/api/repos/${repo.repoId}/index-status`).then(setIndexStatus).catch(() => setIndexStatus(null));
  }, [repo?.repoId, repo?.status, repo?.indexedAt]); // eslint-disable-line react-hooks/exhaustive-deps

  const newChat = useCallback(async (id) => {
    if (creating.current) return;
    creating.current = true;
    try {
      const s = await api('/api/chats', { method: 'POST', body: { repoId: id } });
      setSessions((prev) => [s, ...prev]);
      setSession(s);
    } catch (e) {
      toast.push({ tone: 'err', text: e.message });
    } finally {
      creating.current = false;
    }
  }, [toast]);

  const loadSessions = useCallback(async (id, { select = true } = {}) => {
    const list = await api(`/api/chats/repo/${id}`);
    setSessions(list);
    if (!select) return;
    if (list.length) setSession(await api(`/api/chats/${list[0].sessionId}`));
    else await newChat(id);
  }, [newChat]);

  useEffect(() => {
    setSession(null);
    setSessions([]);
    setSource(null);
    if (repoId && queryable) loadSessions(repoId).catch((e) => toast.push({ tone: 'err', text: e.message }));
  }, [repoId, queryable]); // eslint-disable-line react-hooks/exhaustive-deps

  // The source panel belongs to the page that opened it; leaving it open covered the next page's content.
  useEffect(() => { setSource(null); }, [view]);

  const navigate = (v) => {
    setNavOpen(false);
    if (v === 'repos' || v === 'system') { setRepoId(null); setView(v); return; }
    setView(v);
  };
  const openRepo = (id) => { setRepoId(id); setView('overview'); setNavOpen(false); };

  const indexRepo = async (url, githubToken) => {
    setIndexError(null);
    setIndexing(true);
    try {
      const r = await api('/api/repos/index', { method: 'POST', body: { repoUrl: url, githubToken: githubToken || undefined } });
      setRepos((prev) => [r, ...prev.filter((x) => x.repoId !== r.repoId)]);
      openRepo(r.repoId);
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
    setSyncing(true);
    try {
      const r = await api(`/api/repos/${repo.repoId}/sync`, { method: 'POST', body: {} });
      setRepos((prev) => prev.map((x) => (x.repoId === r.repoId ? r : x)));
      toast.push({ text: repo.indexedAt ? 'Sync started. Only changed files will be re-processed.' : 'Indexing started.' });
    } catch (e) {
      toast.push({ tone: 'err', text: e.message });
    } finally {
      setSyncing(false);
    }
  };

  const deleteRepo = async () => {
    const id = repo.repoId;
    setConfirm(null);
    try {
      await api(`/api/repos/${id}`, { method: 'DELETE' });
      setRepos((prev) => prev.filter((x) => x.repoId !== id));
      navigate('repos');
      toast.push({ tone: 'ok', text: 'Repository and its index were deleted.' });
    } catch (e) {
      toast.push({ tone: 'err', text: e.message });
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
      toast.push({ tone: 'err', text: e.message });
    }
  };

  const openSource = (target, siblings) => setSource({ target, siblings: siblings || [] });
  const health = repoHealth(repo, indexStatus);

  let content = null;
  if (view === 'system') content = <SystemView />;
  else if (!repo) {
    if (loaded) content = <RepositoriesView repos={repos} onIndex={indexRepo} indexing={indexing} indexError={indexError} onOpen={openRepo} />;
  } else if (view === 'overview' || !queryable) {
    content = <OverviewView repo={repo} indexStatus={indexStatus} onNavigate={navigate} onSync={syncRepo} busy={syncing}
      onDelete={() => setConfirm({ kind: 'repo' })} onAsk={(q) => { setPendingQuestion(q); setView('ask'); }} />;
  } else if (view === 'ask') {
    content = <ChatView repo={repo} session={session} onOpenSource={openSource} initialQuestion={pendingQuestion}
      onConsumeInitial={() => setPendingQuestion(null)}
      onSessionChanged={async () => {
        const id = session?.sessionId;
        await loadSessions(repo.repoId, { select: false }).catch(() => {});
        if (id) api(`/api/chats/${id}`).then((s) => setSession((cur) => (cur?.sessionId === id ? s : cur))).catch(() => {});
      }} />;
  } else if (view === 'architecture') {
    content = <ArchitectureView repoId={repo.repoId} onOpenSource={(t) => openSource(t)} onSync={syncRepo}
      onImpact={(t) => { setImpactTarget(t); setView('impact'); }} />;
  } else {
    content = <ImpactView repoId={repo.repoId} initialTarget={impactTarget} onOpenSource={(t) => openSource(t)} />;
  }

  return (
    <div className={`shell ${source ? 'with-source' : ''}`}>
      <a href="#main" className="skip-link">Skip to content</a>
      <Sidebar user={auth.user} repos={repos} repo={repo} view={repo ? view : view === 'system' ? 'system' : 'repos'}
        onNavigate={navigate} onSelectRepo={openRepo} sessions={sessions} activeSessionId={session?.sessionId}
        onSelectSession={async (id) => setSession(await api(`/api/chats/${id}`))}
        onNewChat={() => repo && newChat(repo.repoId)} onDeleteSession={(s) => setConfirm({ kind: 'session', s })}
        onLogout={onLogout} open={navOpen} />
      {navOpen && <div className="scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />}
      <main className="main" id="main">
        <div className="mobile-bar">
          <IconButton icon={Menu} label="Open navigation" tooltip={false} onClick={() => setNavOpen(true)} />
          <span className="truncate">{repo ? `${repo.owner}/${repo.name}` : 'RepoReader'}</span>
        </div>
        {repo && view !== 'overview' && health.kind === 'syncing' && (
          <div className="sync-strip">
            <RefreshCw size={13} className="spin" aria-hidden="true" />
            <span>Syncing. Answers use the previous index until the sync finishes.</span>
            <IndexProgress progress={repo.progress} compact />
          </div>
        )}
        {repo && view !== 'overview' && health.kind === 'needs_sync' && (
          <div className="pad-x"><Notice tone="warn" title="This repository needs a sync" action={<Button size="sm" icon={RefreshCw} onClick={syncRepo}>Sync</Button>}>{health.reason}</Notice></div>
        )}
        <div className="view">{content}</div>
      </main>
      {source && repo && (
        <SourceViewer repoId={repo.repoId} target={source.target} siblings={source.siblings}
          onNavigate={(t) => setSource((s) => ({ ...s, target: t }))} onClose={() => setSource(null)} />
      )}
      {confirm?.kind === 'repo' && (
        <Dialog title="Delete repository?" onClose={() => setConfirm(null)}
          actions={<><Button variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button><Button variant="danger" onClick={deleteRepo}>Delete</Button></>}>
          This removes the vectors, parsed structure, stored source copy and all chats for <strong>{repo.owner}/{repo.name}</strong>.
        </Dialog>
      )}
      {confirm?.kind === 'session' && (
        <Dialog title="Delete chat?" onClose={() => setConfirm(null)}
          actions={<><Button variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button><Button variant="danger" onClick={() => deleteSession(confirm.s)}>Delete</Button></>}>
          “{confirm.s.title}” will be permanently deleted.
        </Dialog>
      )}
    </div>
  );
}

export default function App() {
  const [auth, setAuth] = useState(loadSession);
  const logout = useCallback(() => { saveSession(null); setAuth(null); window.history.replaceState(null, '', '#/repos'); }, []);
  useEffect(() => setUnauthorizedHandler(logout), [logout]);
  return (
    <ToastProvider>
      {auth ? <Workspace auth={auth} onLogout={logout} /> : <AuthScreen onLogin={(s) => { saveSession(s); setAuth(s); }} />}
    </ToastProvider>
  );
}
