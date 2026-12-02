import React, { useState } from 'react';
import { Terminal } from 'lucide-react';
import { api } from '../lib/api';
import { Button, Field, Notice } from './ui';

export default function AuthScreen({ onLogin }) {
  const [mode, setMode] = useState('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === 'register') await api('/api/auth/register', { method: 'POST', body: { username, password } });
      const data = await api('/api/auth/login', { method: 'POST', body: { username, password } });
      onLogin({ token: data.token, user: data.user });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth">
      <div className="auth-card">
        <div className="sidebar-brand"><Terminal size={16} aria-hidden="true" /> RepoReader</div>
        <div>
          <h1>{mode === 'login' ? 'Sign in' : 'Create an account'}</h1>
          <p className="muted">Grounded answers about any GitHub codebase, with citations to exact lines.</p>
        </div>
        <form onSubmit={submit} className="stack">
          <Field label="Username">
            <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required minLength={3} maxLength={32} />
          </Field>
          <Field label="Password" hint={mode === 'register' ? 'At least 8 characters.' : undefined}>
            <input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password}
              onChange={(e) => setPassword(e.target.value)} required minLength={mode === 'register' ? 8 : 1} maxLength={128} />
          </Field>
          {error && <Notice tone="err">{error}</Notice>}
          <Button type="submit" variant="primary" loading={busy}>{mode === 'login' ? 'Sign in' : 'Create account'}</Button>
        </form>
        <p className="muted small">
          {mode === 'login' ? 'New here? ' : 'Already have an account? '}
          <button type="button" className="link" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(null); }}>
            {mode === 'login' ? 'Create an account' : 'Sign in'}
          </button>
        </p>
      </div>
    </main>
  );
}
