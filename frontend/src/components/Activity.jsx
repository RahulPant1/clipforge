import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Everything ClipForge is doing, in one place (backend activity.py): video jobs and the one shared background queue
// (stories, explainers, Studio drafts, storyboard images, character steps), in the order they will run.

export function useActivity(intervalMs = 4000) {
  const [data, setData] = useState(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    const load = () => api.activity().then((result) => { if (alive) setData(result) }).catch(() => {})
    load()
    const timer = setInterval(load, intervalMs)
    return () => { alive = false; clearInterval(timer) }
  }, [intervalMs, tick])
  return [data, () => setTick((n) => n + 1)]
}

// Finished work that needs a person (backend activity.attention): failed jobs, clips waiting for review, story
// checks the automatic retakes could not fix. Dismiss hides an item until what is wrong changes.
function NeedsYou({ items, onOpen, onDismissed }) {
  if (!items?.length) return null
  const dismiss = (key) => api.dismissAttention(key).then(onDismissed).catch(() => {})
  return (
    <section className="card activity">
      <h2>Needs you · {items.length}</h2>
      <ol className="activity-list">
        {items.map((item) => (
          <li key={item.key} className="activity-item attention">
            <div>
              <strong>{item.kind_label}</strong>{item.label ? ` · ${item.label}` : ''}
              <div className="small">{item.text}</div>
            </div>
            <span>
              {item.open && <button type="button" className="btn ghost sm" onClick={() => onOpen(item.open)}>Open</button>}
              <button type="button" className="btn ghost sm" onClick={() => dismiss(item.key)}>Dismiss</button>
            </span>
          </li>
        ))}
      </ol>
    </section>
  )
}

export default function Activity({ data, onOpen, onDismissed }) {
  if (!data) return <p className="muted">Loading…</p>
  const items = data.items || []
  return (
    <>
    <NeedsYou items={data.attention} onOpen={onOpen} onDismissed={onDismissed} />
    <section className="card activity">
      <h2>Activity</h2>
      <p className="muted">Everything running or waiting, in the order it will run. Background work runs one job
        at a time on the GPU; you can leave this page.</p>
      {items.length === 0 && <p>Nothing is running. {data.gpu_busy ? 'The GPU is busy with a quick task.' : ''}</p>}
      <ol className="activity-list">
        {items.map((item) => (
          <li key={`${item.kind}-${item.id}-${item.queued_at || ''}`} className={`activity-item ${item.state}`}>
            <div>
              <strong>{item.kind_label}</strong>{item.label ? ` · ${item.label}` : ''}
              <div className="small muted">
                {item.state === 'running' ? (item.message || 'Running') : item.kind === 'video' ? 'Waiting (video queue)'
                  : `Waiting · ${item.position === 1 ? 'next' : `${item.position - 1} ahead`}`}
              </div>
              {item.state === 'running' && item.progress != null &&
                <progress value={item.progress} max={1} style={{ width: '100%' }} />}
            </div>
            {item.open && <button type="button" className="btn ghost sm" onClick={() => onOpen(item.open)}>Open</button>}
          </li>
        ))}
      </ol>
    </section>
    </>
  )
}
