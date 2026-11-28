import React from 'react';
import { Check } from 'lucide-react';
import { progressModel } from '../lib/insights';
import { duration } from '../lib/format';

// Stage-based progress. A percentage is only shown while embedding, where the engine reports a real total;
// every other stage shows an honest indeterminate state.
export default function IndexProgress({ progress, compact }) {
  const m = progressModel(progress);
  return (
    <div className={`index-progress ${compact ? 'compact' : ''}`} aria-live="polite">
      <ol className="stepper" aria-label="Indexing stages">
        {m.stages.filter((s) => s.id !== 'queued' || m.current.id === 'queued').map((s) => (
          <li key={s.id} className={`step step-${s.state}`} aria-current={s.state === 'active' ? 'step' : undefined}>
            <span className="step-dot">{s.state === 'done' ? <Check size={10} aria-hidden="true" /> : null}</span>
            <span className="step-label">{s.label}</span>
          </li>
        ))}
      </ol>
      <div className="progress-line">
        <div className="progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={100}
          aria-valuenow={m.percent ?? undefined} aria-valuetext={m.percent === null ? m.current.label : `${m.percent}%`}>
          <div className={`progress-fill ${m.percent === null ? 'indeterminate' : ''}`} style={m.percent !== null ? { width: `${m.percent}%` } : undefined} />
        </div>
        <div className="progress-meta">
          <span>{m.message || m.current.label}</span>
          {m.counts && <span className="mono">{m.counts}</span>}
          {m.percent !== null && <span className="mono">{m.percent}%</span>}
          {m.elapsedS != null && <span>{duration(m.elapsedS)} elapsed</span>}
          {m.etaS != null && <span>~{duration(m.etaS)} left</span>}
        </div>
      </div>
    </div>
  );
}
