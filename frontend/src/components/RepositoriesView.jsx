import React, { useState } from 'react';
import { FolderGit2, Plus } from 'lucide-react';
import { Button, EmptyState, Field, Notice, StatusPill, repoStatusKey } from './ui';
import { number, relativeTime } from '../lib/format';

export default function RepositoriesView({ repos, onIndex, indexing, indexError, onOpen }) {
  const [url, setUrl] = useState('');
  const [token, setToken] = useState('');
  const [showToken, setShowToken] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (await onIndex(url.trim(), token)) {
      setUrl('');
      setToken('');
      setShowToken(false);
    }
  };

  return (
    <section className="page" aria-labelledby="repos-title">
      <header className="page-head">
        <div>
          <h1 id="repos-title">Repositories</h1>
          <p className="muted">Index a GitHub repository to ask questions about it, explore its architecture and analyse change impact.</p>
        </div>
      </header>

      <form className="add-repo" onSubmit={submit} aria-label="Add a repository">
        <Field label="GitHub repository URL">
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/owner/repo"
            spellCheck={false} autoComplete="off" required />
        </Field>
        {showToken && (
          <Field label="Access token" hint="Only for private repositories. Used for this download and never stored.">
            <input type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" placeholder="ghp_…" />
          </Field>
        )}
        <div className="add-repo-actions">
          <Button type="submit" variant="primary" icon={Plus} loading={indexing} disabled={!url.trim()}>Add and index</Button>
          {!showToken && <button type="button" className="link" onClick={() => setShowToken(true)}>Private repository?</button>}
        </div>
      </form>
      {indexError && <Notice tone="err">{indexError}</Notice>}

      {repos.length === 0 ? (
        <EmptyState icon={FolderGit2} title="No repositories yet">
          Paste a public GitHub URL above. Indexing parses the code (functions, classes, routes, models), filters out
          dependencies and secrets, and builds a searchable index. Small repositories take seconds.
        </EmptyState>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr><th>Repository</th><th>Status</th><th className="num">Files</th><th className="num">Chunks</th><th>Last indexed</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {repos.map((r) => (
                <tr key={r.repoId} className="row-link" onClick={() => onOpen(r.repoId)}>
                  <td>
                    <button type="button" className="link strong" onClick={(e) => { e.stopPropagation(); onOpen(r.repoId); }}>
                      <span className="muted">{r.owner}/</span>{r.name}
                    </button>
                    {r.ref && <span className="badge badge-neutral">{r.ref}</span>}
                  </td>
                  <td><StatusPill status={repoStatusKey(r)} /></td>
                  <td className="num mono">{number(r.fileCount) ?? '—'}</td>
                  <td className="num mono">{number(r.chunkCount) ?? '—'}</td>
                  <td className="muted">{relativeTime(r.indexedAt) || '—'}</td>
                  <td className="num"><Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); onOpen(r.repoId); }}>Open</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
