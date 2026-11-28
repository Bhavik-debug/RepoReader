import React, { useState, useEffect, useRef } from 'react';
import {
  GitBranch,
  Send,
  Terminal,
  Plus,
  Loader2,
  CheckCircle,
  XCircle,
  Search,
  Key,
  LogOut,
  User as UserIcon,
  FileText,
  ChevronRight,
  BookOpen,
  X,
  Trash2,
  RotateCcw
} from 'lucide-react';
import ReactMarkdown from 'react-markdown';

function App() {
  // Auth States
  const [user, setUser] = useState(() => {
    const saved = sessionStorage.getItem('reporeader_user');
    return saved ? JSON.parse(saved) : null;
  });
  const [authMode, setAuthMode] = useState('login'); // 'login' | 'register'
  const [usernameInput, setUsernameInput] = useState('');
  const [passwordInput, setPasswordInput] = useState('');
  const [authError, setAuthError] = useState('');

  // App States
  const [repos, setRepos] = useState([]);
  const [activeRepo, setActiveRepo] = useState(null);
  const [repoUrlInput, setRepoUrlInput] = useState('');
  const [githubTokenInput, setGithubTokenInput] = useState('');
  const [indexingError, setIndexingError] = useState('');
  const [isIndexingSubmitting, setIsIndexingSubmitting] = useState(false);
  const [showRepoSearch, setShowRepoSearch] = useState(false);
  const [repoSearchQuery, setRepoSearchQuery] = useState('');

  // Chat States
  const [sessions, setSessions] = useState([]);
  const [currentSession, setCurrentSession] = useState(null);
  const [questionInput, setQuestionInput] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [deleteConfirmation, setDeleteConfirmation] = useState(null);

  // Citation Drawer States
  const [drawerCitation, setDrawerCitation] = useState(null); // stores active citation showing in sidebar

  // Refs
  const chatBottomRef = useRef(null);
  // Latest repos/activeRepo for the polling interval (avoids re-creating the interval on every state change)
  const reposRef = useRef(repos);
  const activeRepoRef = useRef(activeRepo);
  useEffect(() => { reposRef.current = repos; }, [repos]);
  useEffect(() => { activeRepoRef.current = activeRepo; }, [activeRepo]);
  // Prevents two "New Chat Session"s being created when fetchSessions() runs twice in a row
  const creatingSessionRef = useRef(false);

  // Fetch Repositories list
  const fetchRepos = async () => {
    if (!user) return;
    try {
      const res = await fetch('/api/repos', {
        headers: {
          'x-user-id': user.id
        }
      });
      if (res.ok) {
        const data = await res.json();
        setRepos(data);

        // If there's an active repo, refresh it only when something visible changed
        // (a new object here re-runs the "active repo changed" effect below)
        setActiveRepo(prev => {
          if (!prev) return prev;
          const updated = data.find(r => r.repoId === prev.repoId);
          if (!updated) return prev;
          const changed = updated.status !== prev.status || updated.errorMessage !== prev.errorMessage || updated.chunkCount !== prev.chunkCount;
          return changed ? updated : prev;
        });
      }
    } catch (err) {
      console.error("Failed to fetch repositories:", err);
    }
  };

  // Load repos on login and poll (every 3 s) while any repo is INDEXING
  useEffect(() => {
    if (!user) return;
    fetchRepos();
    const interval = setInterval(() => {
      const anyIndexing = reposRef.current.some(r => r.status === 'INDEXING') || activeRepoRef.current?.status === 'INDEXING';
      if (anyIndexing) {
        fetchRepos();
      }
    }, 3000);
    return () => clearInterval(interval);
  }, [user]);

  // Fetch chat sessions when active repository changes
  useEffect(() => {
    if (activeRepo) {
      fetchSessions();
      // Reset active citation drawer
      setDrawerCitation(null);
    } else {
      setSessions([]);
      setCurrentSession(null);
    }
  }, [activeRepo]);

  // selectLatest=false only refreshes the sidebar list (titles) without switching the open chat
  const fetchSessions = async ({ selectLatest = true } = {}) => {
    if (!activeRepo || !user) return;
    try {
      const res = await fetch(`/api/chats/repo/${activeRepo.repoId}`, {
        headers: {
          'x-user-id': user.id
        }
      });
      if (res.ok) {
        const data = await res.json();
        setSessions(data);
        if (!selectLatest) return;
        if (data.length > 0) {
          // Load the latest session
          fetchSessionDetails(data[0].sessionId);
        } else if (activeRepo.status === 'READY') {
          // No sessions yet for an indexed repo: create the first one
          setCurrentSession(null);
          handleNewChat();
        } else {
          setCurrentSession(null);
        }
      }
    } catch (err) {
      console.error("Failed to fetch sessions:", err);
    }
  };

  const fetchSessionDetails = async (sessionId) => {
    if (!user) return;
    try {
      const res = await fetch(`/api/chats/${sessionId}`, {
        headers: {
          'x-user-id': user.id
        }
      });
      if (res.ok) {
        const data = await res.json();
        setCurrentSession(data);
        setTimeout(() => scrollToBottom(), 50);
      }
    } catch (err) {
      console.error("Failed to fetch session details:", err);
    }
  };

  const scrollToBottom = () => {
    if (chatBottomRef.current) {
      const parent = chatBottomRef.current.parentElement;
      if (parent) {
        parent.scrollTo({ top: parent.scrollHeight, behavior: 'smooth' });
      }
    }
  };

  // Auth Handlers
  const handleAuth = async (e) => {
    e.preventDefault();
    setAuthError('');
    if (!usernameInput || !passwordInput) {
      setAuthError('Please fill in all fields');
      return;
    }

    const endpoint = authMode === 'login' ? '/api/auth/login' : '/api/auth/register';
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: usernameInput, password: passwordInput })
      });

      const data = await res.json();
      if (!res.ok) {
        setAuthError(data.error || 'Authentication failed');
        return;
      }

      if (authMode === 'login') {
        const loggedInUser = { username: data.user.username, id: data.user.id };
        setUser(loggedInUser);
        sessionStorage.setItem('reporeader_user', JSON.stringify(loggedInUser));
        setUsernameInput('');
        setPasswordInput('');
      } else {
        // After registration, auto login
        setAuthMode('login');
        setAuthError('Registration successful. Please login now.');
      }
    } catch (err) {
      setAuthError('Connection failed');
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem('reporeader_user');
    window.location.reload();
  };

  const handleDeleteChatClick = (sessionId, e) => {
    e.stopPropagation();
    setDeleteConfirmation(sessionId);
  };

  const executeDeleteChat = async (sessionId) => {
    if (!user) return;
    try {
      const res = await fetch(`/api/chats/${sessionId}`, {
        method: 'DELETE',
        headers: {
          'x-user-id': user.id
        }
      });
      if (res.ok) {
        const remaining = sessions.filter(s => s.sessionId !== sessionId);
        setSessions(remaining);
        if (currentSession?.sessionId === sessionId) {
          setCurrentSession(null);
          if (remaining.length > 0) {
            fetchSessionDetails(remaining[0].sessionId);
          } else {
            handleNewChat();
          }
        }
      } else {
        const data = await res.json();
        alert(data.error || 'Failed to delete chat session');
      }
    } catch (err) {
      console.error("Failed to delete chat session:", err);
      alert('Connection failed');
    }
  };

  // Ask the backend to index (or re-index after a failure) a repository; returns true on success
  const submitIndexRequest = async (repoUrl, githubToken) => {
    if (!user) {
      setIndexingError('You must be logged in to index a codebase');
      return false;
    }
    setIndexingError('');
    setIsIndexingSubmitting(true);
    try {
      const res = await fetch('/api/repos/index', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'x-user-id': user.id
        },
        body: JSON.stringify({
          repoUrl,
          githubToken: githubToken || undefined
        })
      });

      const data = await res.json();
      if (!res.ok) {
        setIndexingError(data.error || 'Indexing failed');
        return false;
      }

      // Add to repository list and set active
      setRepos(prev => [data, ...prev.filter(r => r.repoId !== data.repoId)]);
      setActiveRepo(data);
      return true;
    } catch (err) {
      setIndexingError('Connection failed');
      return false;
    } finally {
      setIsIndexingSubmitting(false);
    }
  };

  // Index New Codebase
  const handleIndexRepo = async (e) => {
    e.preventDefault();
    if (!repoUrlInput.trim()) {
      setIndexingError('Repository URL is required');
      return;
    }
    const ok = await submitIndexRequest(repoUrlInput.trim(), githubTokenInput);
    if (ok) {
      setRepoUrlInput('');
      setGithubTokenInput('');
    }
  };

  // Retry a failed ingestion with the same URL (token from the form, if one was typed)
  const handleRetryIndex = () => {
    if (!activeRepo) return;
    submitIndexRequest(activeRepo.repoUrl, githubTokenInput);
  };

  // Start a new chat session for active repository
  const handleNewChat = async () => {
    if (!activeRepo || !user || activeRepo.status !== 'READY' || creatingSessionRef.current) return;
    creatingSessionRef.current = true;
    try {
      const res = await fetch('/api/chats', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'x-user-id': user.id
        },
        body: JSON.stringify({
          repoId: activeRepo.repoId,
          title: 'New Chat Session'
        })
      });

      if (res.ok) {
        const newSession = await res.json();
        setSessions(prev => [newSession, ...prev]);
        setCurrentSession(newSession);
      }
    } catch (err) {
      console.error("Failed to create new chat session:", err);
    } finally {
      creatingSessionRef.current = false;
    }
  };

  // Submit User RAG Query & Stream SSE Response
  const handleQuerySubmit = async (e) => {
    e.preventDefault();
    if (!questionInput.trim() || !currentSession || isStreaming || activeRepo?.status !== 'READY' || !user) return;

    const question = questionInput.trim();
    setQuestionInput('');
    setIsStreaming(true);

    // 1. Add user message locally
    const userMsg = { role: 'user', content: question, createdAt: new Date() };

    // Create placeholders for streaming message
    const placeholderAssistantMsg = {
      role: 'assistant',
      content: '',
      citations: [],
      createdAt: new Date(),
      isStreaming: true
    };

    setCurrentSession(prev => ({
      ...prev,
      messages: [...prev.messages, userMsg, placeholderAssistantMsg]
    }));
    setTimeout(() => scrollToBottom(), 50);

    try {
      const response = await fetch(`/api/chats/${currentSession.sessionId}/query`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'x-user-id': user.id
        },
        body: JSON.stringify({ question })
      });

      if (!response.ok) {
        throw new Error("Failed to initialize chat connection");
      }

      // 2. Read SSE stream chunks
      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8'); //Streams don't send normal strings. They send bytes
      let buffer = '';

      let answerContent = '';
      let citationsList = [];

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');

        // Save the last potentially incomplete line back to the buffer
        buffer = lines.pop();

        for (const line of lines) {
          const trimmed = line.trim();
          if (trimmed.startsWith('data: ')) {
            // Parse separately so a real server-sent error is not swallowed by the "ignore bad JSON" catch below
            let data;
            try {
              data = JSON.parse(trimmed.slice(6));
            } catch (err) {
              continue; // Ignore incomplete json parsing errors
            }
            if (data.type === 'error') {
              throw new Error(data.error);
            }
            try {
              if (data.type === 'citations') {
                citationsList = data.citations;
                setCurrentSession(prev => {
                  const updatedMessages = [...prev.messages];
                  const last = updatedMessages[updatedMessages.length - 1];
                  if (last && last.role === 'assistant') {
                    last.citations = citationsList;
                  }
                  return { ...prev, messages: updatedMessages };
                });
              } else if (data.type === 'token') {
                answerContent += data.token;
                setCurrentSession(prev => {
                  const updatedMessages = [...prev.messages];
                  const last = updatedMessages[updatedMessages.length - 1];
                  if (last && last.role === 'assistant') {
                    last.content = answerContent;
                  }
                  return { ...prev, messages: updatedMessages };
                });
                scrollToBottom();
              } else if (data.type === 'done') {
                // Done event
              }
              // 'reasoning' events (LLM thinking mode) are intentionally not rendered
            } catch (err) {
              // Ignore rendering hiccups for a single event
            }
          }
        }
      }

      // Mark streaming completed
      setCurrentSession(prev => {
        const updatedMessages = [...prev.messages];
        const last = updatedMessages[updatedMessages.length - 1];
        if (last && last.role === 'assistant') {
          delete last.isStreaming;
        }
        return { ...prev, messages: updatedMessages };
      });

      // Update session title locally in sessions sidebar list if it's the first message
      setSessions(prev => prev.map(s => {
        if (s.sessionId === currentSession.sessionId && s.title === 'New Chat Session') {
          return { ...s, title: question.slice(0, 30) + (question.length > 30 ? '...' : '') };
        }
        return s;
      }));

    } catch (err) {
      console.error("Streaming failed:", err);
      setCurrentSession(prev => {
        const updatedMessages = [...prev.messages];
        const last = updatedMessages[updatedMessages.length - 1];
        if (last && last.role === 'assistant') {
          last.content = `❌ Error: ${err.message || 'Stream processing failed'}`;
          delete last.isStreaming;
        }
        return { ...prev, messages: updatedMessages };
      });
    } finally {
      setIsStreaming(false);
      fetchSessions({ selectLatest: false }); // Refresh sidebar titles without switching chats
    }
  };

  // Open the citation code block viewer drawer
  // Open the citation code block viewer drawer (citations carry raw_code_content from the engine)
  const handleOpenCitation = (citation) => {
    setDrawerCitation(citation);
  };

  const filteredRepos = repos.filter(r =>
    r.name.toLowerCase().includes(repoSearchQuery.toLowerCase()) ||
    r.owner.toLowerCase().includes(repoSearchQuery.toLowerCase())
  );

  return (
    <div className="app-container">

      {/* 1. LEFT SIDEBAR */}
      <div className="sidebar">

        <div className="sidebar-header">
          <Terminal className="logo-icon" size={24} />
          <span className="logo-text">RepoReader</span>
        </div>

        <div className="sidebar-content">

          {/* User Auth Info panel */}
          {!user ? (
            <div className="auth-panel">
              <div className="auth-title">
                {authMode === 'login' ? 'Developer Login' : 'Developer Signup'}
              </div>
              <form className="auth-form" onSubmit={handleAuth}>
                <input
                  type="text"
                  className="input-field"
                  placeholder="Username"
                  value={usernameInput}
                  onChange={(e) => setUsernameInput(e.target.value)}
                />
                <input
                  type="password"
                  className="input-field"
                  placeholder="Password"
                  value={passwordInput}
                  onChange={(e) => setPasswordInput(e.target.value)}
                />
                <button type="submit" className="btn-primary">
                  {authMode === 'login' ? 'Login' : 'Register'}
                </button>
              </form>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem' }}>
                <span style={{ color: 'var(--text-muted)' }}>
                  {authMode === 'login' ? "New developer?" : "Already have an account?"}
                </span>
                <span
                  style={{ color: 'var(--primary)', cursor: 'pointer', fontWeight: 600 }}
                  onClick={() => {
                    setAuthMode(authMode === 'login' ? 'register' : 'login');
                    setAuthError('');
                  }}
                >
                  {authMode === 'login' ? 'Create account' : 'Sign in'}
                </span>
              </div>
              {authError && <div style={{ color: 'var(--danger)', fontSize: '0.8rem', marginTop: 4 }}>{authError}</div>}
            </div>
          ) : (
            <div className="auth-panel">
              <div className="user-info">
                <div className="user-avatar">{user.username[0].toUpperCase()}</div>
                <div>
                  <div style={{ fontWeight: 600, fontSize: '0.9rem' }}>{user.username}</div>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Authorized Developer</div>
                </div>
              </div>
              <button onClick={handleLogout} className="btn-secondary" style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 6, justifyContent: 'center' }}>
                <LogOut size={14} /> Log out
              </button>
            </div>
          )}

          {/* Ingest New Repository Form */}
          <div className="auth-panel">
            <div className="auth-title">Index New Codebase</div>
            <form className="auth-form" onSubmit={handleIndexRepo}>
              <input
                type="text"
                className="input-field"
                placeholder="https://github.com/owner/repo"
                value={repoUrlInput}
                onChange={(e) => setRepoUrlInput(e.target.value)}
              />
              <input
                type="password"
                className="input-field"
                placeholder="GitHub PAT (Optional)"
                value={githubTokenInput}
                onChange={(e) => setGithubTokenInput(e.target.value)}
              />
              <button type="submit" className="btn-primary" disabled={isIndexingSubmitting}>
                {isIndexingSubmitting ? (
                  <Loader2 className="animate-spin" size={16} />
                ) : (
                  <Plus size={16} />
                )}
                Ingest Codebase
              </button>
            </form>
            {indexingError && <div style={{ color: 'var(--danger)', fontSize: '0.8rem' }}>{indexingError}</div>}
          </div>

          {/* List of Indexed Repositories */}
          <div>
            <div className="section-title">
              <span>Codebases</span>
              <Search
                size={14}
                style={{ color: showRepoSearch ? 'var(--primary)' : 'var(--text-secondary)', cursor: 'pointer' }}
                onClick={() => {
                  setShowRepoSearch(!showRepoSearch);
                  if (showRepoSearch) setRepoSearchQuery('');
                }}
              />
            </div>

            {showRepoSearch && (
              <div style={{ padding: '0 4px 8px 4px' }}>
                <input
                  type="text"
                  className="input-field"
                  placeholder="Filter codebases..."
                  value={repoSearchQuery}
                  onChange={(e) => setRepoSearchQuery(e.target.value)}
                  style={{ margin: 0, padding: '4px 8px', fontSize: '0.8rem', width: '100%', boxSizing: 'border-box' }}
                  autoFocus
                />
              </div>
            )}

            {filteredRepos.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem', textAlign: 'center', padding: '12px 0' }}>
                {repos.length === 0 ? 'No repositories indexed yet.' : 'No matching repositories.'}
              </div>
            ) : (
              <div className="repo-list">
                {filteredRepos.map((r) => (
                  <div
                    key={r.repoId}
                    className={`repo-card ${activeRepo?.repoId === r.repoId ? 'active' : ''}`}
                    onClick={() => setActiveRepo(r)}
                  >
                    <div className="repo-name">{r.name}</div>
                    <div className="repo-owner">{r.owner}</div>

                    {r.status === 'INDEXING' && (
                      <span className="status-badge status-indexing">
                        <Loader2 className="animate-spin" size={10} /> Indexing
                      </span>
                    )}
                    {r.status === 'READY' && (
                      <span className="status-badge status-ready">
                        <CheckCircle size={10} /> Ready
                      </span>
                    )}
                    {r.status === 'FAILED' && (
                      <span className="status-badge status-failed">
                        <XCircle size={10} /> Ingestion Failed
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Active Chats sessions list if repo active */}
          {activeRepo && (
            <div>
              <div className="section-title">
                <span>Chat History</span>
                <button onClick={handleNewChat} className="btn-secondary" style={{ padding: '2px 6px', fontSize: '0.75rem' }}>
                  New Chat
                </button>
              </div>
              <div className="repo-list" style={{ marginTop: 8 }}>
                {sessions.map(s => (
                  <div
                    key={s.sessionId}
                    className={`repo-card ${currentSession?.sessionId === s.sessionId ? 'active' : ''}`}
                    onClick={() => fetchSessionDetails(s.sessionId)}
                    style={{ padding: '8px 10px', fontSize: '0.85rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}
                  >
                    <div style={{ textOverflow: 'ellipsis', overflow: 'hidden', whiteSpace: 'nowrap', flex: 1 }}>
                      {s.title}
                    </div>
                    <button
                      onClick={(e) => handleDeleteChatClick(s.sessionId, e)}
                      style={{
                        background: 'transparent',
                        border: 'none',
                        color: 'var(--text-muted)',
                        cursor: 'pointer',
                        padding: 2,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        borderRadius: 4
                      }}
                      onMouseEnter={(e) => e.currentTarget.style.color = 'var(--danger)'}
                      onMouseLeave={(e) => e.currentTarget.style.color = 'var(--text-muted)'}
                      title="Delete chat"
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

        </div>

        <div className="sidebar-footer">
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            RepoReader Engine v1.0.0
          </div>
        </div>

      </div>

      {/* 2. CHAT WORKSPACE AREA */}
      <div className="chat-area">

        {/* Workspace Header */}
        <div className="chat-header">
          {activeRepo ? (
            <div className="header-title-container">
              <div className="header-title">{activeRepo.owner} / {activeRepo.name}</div>
              <div className="header-subtitle">
                <GitBranch size={12} />
                <span>Default Branch</span>
                <span>•</span>
                {activeRepo.status === 'INDEXING' ? (
                  <span style={{ color: 'var(--warning)', display: 'flex', alignItems: 'center', gap: 4 }}>
                    <Loader2 className="animate-spin" size={12} /> Indexing codebase...
                  </span>
                ) : activeRepo.status === 'READY' ? (
                  <span style={{ color: 'var(--success)' }}>
                    🟢 Ingestion Completed{activeRepo.chunkCount ? ` · ${activeRepo.chunkCount} chunks` : ''}
                  </span>
                ) : (
                  <span style={{ color: 'var(--danger)' }}>🔴 Ingestion Failed</span>
                )}
              </div>
            </div>
          ) : (
            <div className="header-title-container">
              <div className="header-title">Select a Codebase</div>
              <div className="header-subtitle">Select or index a repository from the left panel to begin onboarding.</div>
            </div>
          )}
        </div>

        {/* Messaging Container */}
        <div className="chat-messages">
          {!activeRepo ? (
            <div className="chat-welcome">
              <Terminal className="welcome-icon" />
              <h1 className="welcome-title">Begin Technical Onboarding</h1>
              <p className="welcome-text">
                RepoReader downloads repositories from GitHub, chunks your codebases semantically, indexes them into a local Qdrant vector database, and lets you chat in real-time with file citations.
              </p>
            </div>
          ) : activeRepo.status === 'INDEXING' ? (
            <div className="chat-welcome">
              <Loader2 className="animate-spin welcome-icon" />
              <h1 className="welcome-title">Indexing In Progress...</h1>
              <p className="welcome-text">
                We are downloading your repository zipball, running the intelligence filter to remove code noise, calculating local Hugging Face embeddings, and storing them in Qdrant. This chat terminal will activate automatically when ready.
              </p>
            </div>
          ) : activeRepo.status === 'FAILED' ? (
            <div className="chat-welcome">
              <XCircle className="welcome-icon" style={{ color: 'var(--danger)' }} />
              <h1 className="welcome-title">Ingestion Failed</h1>
              <p className="welcome-text" style={{ color: 'var(--danger)' }}>
                {activeRepo.errorMessage || 'We encountered an error index-processing this codebase. Make sure the repository URL is public, or provide a valid GitHub Personal Access Token.'}
              </p>
              <button
                className="btn-primary"
                onClick={handleRetryIndex}
                disabled={isIndexingSubmitting}
                style={{ margin: '8px auto 0', width: 'auto', padding: '8px 20px' }}
              >
                {isIndexingSubmitting ? <Loader2 className="animate-spin" size={16} /> : <RotateCcw size={16} />}
                Retry Indexing
              </button>
            </div>
          ) : currentSession?.messages.length === 0 ? (
            <div className="chat-welcome">
              <CheckCircle className="welcome-icon" style={{ color: 'var(--success)' }} />
              <h1 className="welcome-title" style={{ display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'center' }}>
                🟢 Codebase Indexed!
              </h1>
              <p className="welcome-text">
                The AI/Math processing engine has successfully vectorized this codebase into Qdrant. Ask me anything about this repository's functions, routes, database schemas, or flows.
              </p>
            </div>
          ) : (
            currentSession?.messages.map((m, idx) => (
              <div key={idx} className={`message-row ${m.role === 'user' ? 'user' : 'assistant'}`}>
                <div className="message-bubble">
                  {/* Assistant answers are Markdown (headings, lists, code blocks); user messages are plain text */}
                  {m.role === 'assistant' ? (
                    <div className="markdown-body">
                      <ReactMarkdown>{m.content}</ReactMarkdown>
                    </div>
                  ) : (
                    m.content.split('\n').map((line, lIdx) => <p key={lIdx}>{line}</p>)
                  )}

                  {/* Render citations tag if assistant */}
                  {m.role === 'assistant' && m.citations && m.citations.length > 0 && (
                    <div className="citations-container">
                      <div className="citations-title">
                        <BookOpen size={12} />
                        <span>Sources Referenced:</span>
                      </div>
                      <div className="citations-list">
                        {m.citations.map((cit, cIdx) => (
                          <div
                            key={cIdx}
                            className="citation-tag"
                            onClick={() => handleOpenCitation(cit)}
                          >
                            <FileText size={10} />
                            <span>{cit.file_name} (L{cit.start_line}-{cit.end_line})</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {m.isStreaming && (
                    <span style={{ display: 'inline-flex', alignItems: 'center', marginLeft: 8 }}>
                      <Loader2 className="animate-spin" size={14} style={{ color: 'var(--primary)' }} />
                    </span>
                  )}
                </div>
              </div>
            ))
          )}
          <div ref={chatBottomRef} />
        </div>

        {/* Input Bar */}
        {activeRepo && activeRepo.status === 'READY' && (
          <div className="chat-input-container">
            <form onSubmit={handleQuerySubmit}>
              <div className="chat-input-wrapper">
                <textarea
                  className="chat-textarea"
                  placeholder="Ask a technical question about this codebase..."
                  value={questionInput}
                  onChange={(e) => setQuestionInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      handleQuerySubmit(e);
                    }
                  }}
                  disabled={isStreaming}
                />
                <button
                  type="submit"
                  className="chat-send-btn"
                  disabled={!questionInput.trim() || isStreaming}
                >
                  {isStreaming ? (
                    <Loader2 className="animate-spin" size={16} />
                  ) : (
                    <Send size={16} />
                  )}
                </button>
              </div>
            </form>
          </div>
        )}

      </div>

      {/* 3. RADIAL CITATION DRAWER MODAL */}
      {drawerCitation && (
        <>
          <div className="overlay" onClick={() => setDrawerCitation(null)} />
          <div className="citations-modal">
            <div className="modal-header">
              <div>
                <div className="modal-title">Source Reference Code</div>
                <div className="modal-subtitle">{drawerCitation.file_path} (Lines {drawerCitation.start_line}-{drawerCitation.end_line})</div>
              </div>
              <button className="modal-close-btn" onClick={() => setDrawerCitation(null)}>
                <X size={20} />
              </button>
            </div>
            <div className="modal-content">
              <pre style={{
                fontFamily: 'var(--font-mono)',
                background: '#06070a',
                padding: 16,
                borderRadius: 8,
                overflowX: 'auto',
                border: '1px solid var(--border-color)',
                color: '#e2e8f0',
                fontSize: '0.85rem',
                lineHeight: 1.5,
                whiteSpace: 'pre-wrap'
              }}>
                <code>
                  {drawerCitation.raw_code_content || '// Code snippet loading or not available in citation...'}
                </code>
              </pre>
            </div>
          </div>
        </>
      )}

      {/* 4. CUSTOM CONFIRMATION MODAL FOR DELETING CHAT */}
      {deleteConfirmation && (
        <>
          <div className="overlay" onClick={() => setDeleteConfirmation(null)} />
          <div className="confirm-modal">
            <div className="confirm-modal-header">
              <div className="confirm-modal-title">Delete Chat Session</div>
            </div>
            <div className="confirm-modal-content">
              Are you sure you want to delete this chat session? This action cannot be undone.
            </div>
            <div className="confirm-modal-actions">
              <button
                className="btn-secondary"
                onClick={() => setDeleteConfirmation(null)}
                style={{ padding: '6px 12px', fontSize: '0.8rem' }}
              >
                Cancel
              </button>
              <button
                className="btn-primary"
                onClick={() => {
                  executeDeleteChat(deleteConfirmation);
                  setDeleteConfirmation(null);
                }}
                style={{
                  padding: '6px 12px',
                  fontSize: '0.8rem',
                  background: 'var(--danger)',
                  borderColor: 'var(--danger)',
                  color: 'white'
                }}
              >
                Delete
              </button>
            </div>
          </div>
        </>
      )}

    </div>
  );
}

export default App;
