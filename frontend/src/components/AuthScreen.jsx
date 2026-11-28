import React, { useState } from 'react';
import { Terminal } from 'lucide-react';
import { api } from '../lib/api';

export default function AuthScreen({ onLogin }) {
  const [mode, setMode] = useState('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setMessage(null);
    setBusy(true);
    try {
      if (mode === 'register') {
        await api('/api/auth/register', { method: 'POST', body: { username, password } });
      }
      const data = await api('/api/auth/login', { method: 'POST', body: { username, password } });
      onLogin({ token: data.token, user: data.user });
    } catch (err) {
      setMessage({ kind: 'err', text: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth">
      <div className="auth-card">
        <div className="brand"><Terminal size={18} aria-hidden="true" /> RepoReader</div>
        <p className="muted">Ask questions about a GitHub repository and get answers tied to exact files and lines.</p>
        <div className="segmented" role="tablist" aria-label="Authentication mode">
          {['login', 'register'].map((m) => (
            <button key={m} type="button" role="tab" aria-selected={mode === m} className={mode === m ? 'active' : ''}
              onClick={() => { setMode(m); setMessage(null); }}>
              {m === 'login' ? 'Sign in' : 'Create account'}
            </button>
          ))}
        </div>
        <form onSubmit={submit} className="stack">
          <label className="field">
            <span>Username</span>
            <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required minLength={3} maxLength={32} />
          </label>
          <label className="field">
            <span>Password</span>
            <input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password}
              onChange={(e) => setPassword(e.target.value)} required minLength={mode === 'register' ? 8 : 1} maxLength={128} />
            {mode === 'register' && <small className="muted">At least 8 characters.</small>}
          </label>
          {message && <div className={`banner banner-${message.kind}`} role="alert">{message.text}</div>}
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
        </form>
      </div>
    </main>
  );
}
