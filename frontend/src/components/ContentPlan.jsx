import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { PLATFORMS } from '../util.js'

// The whole video at a glance (backend content_plan.py): which approved shorts go to which platform, in which of
// that platform's angles (a list → X thread, a number → stat hook, a lesson → LinkedIn lesson…), what to post first,
// and which clips fit nowhere well. Rules only, instant; refetched when the job changes. "Write it this way" asks
// for that angle (one model call, like 🎲 New angle).

export function useJobPlan(job) {
  const [data, setData] = useState(null)
  useEffect(() => {
    let alive = true
    api.jobPlan(job.id).then((result) => { if (alive) setData(result) }).catch(() => {})
    return () => { alive = false }
  }, [job.id, job.updated_at])
  return data
}

const POST_STATE = {
  missing: 'no post yet',
  planned: '✓ written this way',
}

export default function ContentPlan({ job, busy, act, onPick }) {
  const plan = useJobPlan(job)
  const [open, setOpen] = useState(true)
  const [working, setWorking] = useState('')
  if (!plan) return null
  const icons = Object.fromEntries(PLATFORMS.map((p) => [p.key, p.icon]))
  const write = async (platform, item) => {
    const clip = job.clips.find((c) => c.index === item.clip)
    if (clip?.content?.[platform]?.edited && !confirm('Replace your edited text with a post in this angle?')) return
    setWorking(`${platform}:${item.clip}`)
    try { await act(() => api.regenerate(job.id, item.clip, platform, item.angle)) } catch { /* shown by Workspace */ }
    finally { setWorking('') }
  }
  const canWrite = job.status === 'done' && !busy
  return (
    <div className="content-plan">
      <div className="review-head">
        <button className="linkbtn" onClick={() => setOpen(!open)}>{open ? '▾' : '▸'} <b>Content plan</b></button>
        <span className="muted">{plan.summary}</span>
      </div>
      {open && <>
        <div className="plan-cols">
          {plan.platforms.map((p) => (
            <div key={p.key} className={`plan-col${p.active ? '' : ' inactive'}`}>
              <h4><span className="picon">{icons[p.key]}</span> {p.name}</h4>
              {!p.active && <p className="muted small">You don't post here (Brand → Audiences).</p>}
              {p.active && !p.items.length && <p className="muted small">No short fits well enough.</p>}
              {p.items.map((item) => (
                <div key={item.clip} className="plan-item">
                  <div>
                    {item.first && <span className="tag good">post first</span>}{' '}
                    <button className="linkbtn" onClick={() => onPick?.(p.key, item.clip)}>#{item.clip} {item.title}</button>
                    <span className="fit-badge good" title={item.why}>{item.score}</span>
                  </div>
                  <div className="small"><b>{item.angle_label}</b> · {item.format}
                    {item.extras.length > 0 && <> + {item.extras.join(', ')}</>}</div>
                  <div className="muted small">{item.because}</div>
                  <div className="small">
                    {item.post === 'other_angle'
                      ? <span className="muted">written as {item.post_angle}</span>
                      : <span className={item.post === 'planned' ? '' : 'muted'}>{POST_STATE[item.post]}</span>}
                    {item.post !== 'planned' && canWrite && (
                      <button className="small" disabled={!!working} onClick={() => write(p.key, item)}>
                        {working === `${p.key}:${item.clip}` ? 'Writing…' : 'Write it this way'}
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
        {plan.left_out.length > 0 && (
          <details className="small">
            <summary>Left out ({plan.left_out.length}): fits nowhere well</summary>
            <ul>
              {plan.left_out.map((item) => (
                <li key={item.clip}>#{item.clip} {item.title} <span className="muted">
                  best {item.best} {item.score}/10 · {item.why}</span></li>
              ))}
            </ul>
          </details>
        )}
      </>}
    </div>
  )
}
