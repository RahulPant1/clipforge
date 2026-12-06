import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { PLATFORMS } from '../util.js'

// Where each clip fits (backend fit.py): YouTube Shorts / Reels / X / LinkedIn, 1-10. Rules on the clip as it is
// now (length, hook, judge verdict, numbers, what is on screen, work words, opinions, lists, swearing), plus — when
// asked — the language model's fit and a one-line why. Refetched whenever the job changes (a trim changes it).

export function useJobFit(job) {
  const [data, setData] = useState(null)
  useEffect(() => {
    let alive = true
    api.jobFit(job.id).then((result) => { if (alive) setData(result) }).catch(() => {})
    return () => { alive = false }
  }, [job.id, job.updated_at])
  return data
}

const level = (score) => (score >= 8 ? 'good' : score >= 5 ? 'ok' : 'poor')

export function FitBadges({ fit, only }) {
  if (!fit) return null
  return <span className="fit-badges">
    {PLATFORMS.filter((p) => !only || p.key === only).map((p) => {
      const item = fit.platforms[p.key]
      const tip = [item.why, item.reasons.join(' · ')].filter(Boolean).join('\n')
      return <span key={p.key} className={`fit-badge ${item.active === false ? 'inactive' : level(item.score)}`}
        title={item.active === false ? "You don't post here (Brand → Audiences)" : tip || 'Nothing special for this platform'}>
        <span className="picon">{p.icon}</span> {item.score}
      </span>
    })}
  </span>
}

export default function FitPanel({ job, clip, fit, busy, onChanged }) {
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
  if (!fit) return null
  const best = fit.best.filter((key) => fit.platforms[key].score >= 7)
  const names = Object.fromEntries(PLATFORMS.map((p) => [p.key, p.label]))
  const ask = async () => {
    setAsking(true)
    setError('')
    try { await api.explainFit(job.id, [clip.index]); onChanged?.() } catch (e) { setError(e.message) } finally { setAsking(false) }
  }
  return (
    <div className="fit-panel">
      <div className="review-head">
        <b>Where this fits</b> <FitBadges fit={fit} />
        {fit.outdated && <span className="chip warnchip" title="You changed the clip since Gemma judged it">outdated</span>}
        <button className="btn sm ghost" onClick={() => setOpen(!open)}>{open ? 'Hide why' : 'Why?'}</button>
        <button className="btn sm ghost" disabled={busy || asking} onClick={ask}
          title="Gemma reads the clip and says why it fits each platform (a few seconds; the first call loads the model)">
          {asking ? 'Asking…' : fit.explained ? '↻ Ask Gemma again' : 'Ask Gemma why'}</button>
      </div>
      <p className="small muted">{best.length ? `Best on ${best.map((key) => names[key]).join(', ')}.`
        : 'No platform stands out: a weaker clip, or one that needs context.'}</p>
      {open && <ul className="fit-why">
        {PLATFORMS.map((p) => {
          const item = fit.platforms[p.key]
          return <li key={p.key}><span className={`fit-badge ${level(item.score)}`}>{p.label} {item.score}</span>{' '}
            {item.why || <span className="muted">{item.reasons.join(' · ') || 'nothing special'}</span>}
            {item.model != null && <span className="muted small"> (rules {item.rule}, Gemma {item.model})</span>}
          </li>
        })}
      </ul>}
      {error && <p className="error small">{error}</p>}
    </div>
  )
}
