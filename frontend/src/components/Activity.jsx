import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Everything ClipForge is doing, in one place (backend activity.py): video jobs and the one shared background queue
// (stories, explainers, Studio drafts, storyboard images, character steps), in the order they will run.

export function useActivity(intervalMs = 4000) {
  const [data, setData] = useState(null)
  useEffect(() => {
    let alive = true
    const load = () => api.activity().then((result) => { if (alive) setData(result) }).catch(() => {})
    load()
    const timer = setInterval(load, intervalMs)
    return () => { alive = false; clearInterval(timer) }
  }, [intervalMs])
  return data
}

export default function Activity({ data, onOpen }) {
  if (!data) return <p className="muted">Loading…</p>
  const items = data.items || []
  return (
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
  )
}
