import { api } from '../api.js'

// Shown where the source video would play when it was removed to save space (backend source_archive.py).
// Rendering and producing fetch it again on their own; this button is for watching / cropping / timelines.
export default function SourceArchived({ job, act, busy }) {
  const working = job.status === 'queued' || job.status === 'running'
  return (
    <div className="card source-archived" role="status">
      <p><strong>Source video removed to save space.</strong> Your shorts, transcript and posts are all here,
        and the link is kept: <a href={job.source} target="_blank" rel="noreferrer">{job.source}</a></p>
      <p className="muted">Re-rendering a short downloads it again automatically. To watch it or adjust crops and
        timings, restore it now.</p>
      <button type="button" className="btn" disabled={busy || working}
        onClick={() => act(() => api.restoreSource(job.id)).catch(() => {})}>
        {working ? 'Getting the source video…' : 'Restore source video'}</button>
    </div>
  )
}
