import { useRecovery } from './Recovery.jsx'
import { useEffect, useState } from 'react'
import { api } from '../api.js'

// "Start from an idea": one brief box. ClipForge recommends the kind of video (backend create.py: rules, instant) and
// opens that screen with the brief filled in; the other kinds stay one click away.
export const FORMATS = [
  ['story', 'Animated story', 'Characters act it out: dialogue, a moment, a joke.'],
  ['explainer', 'Whiteboard explainer', 'A hand draws each idea while a voice explains it.'],
  ['studio', 'Narrated short', 'A voice over generated or your own pictures, with captions and music.'],
]

export default function IdeaStart({ onStart }) {
  const [brief, setBrief] = useState('')
  const recovery = useRecovery('idea', '', setBrief)
  const [pick, setPick] = useState(null)
  const [chosen, setChosen] = useState(null)
  useEffect(() => {
    if (!brief.trim()) { setPick(null); return undefined }
    const timer = setTimeout(() => api.recommendFormat(brief.slice(0, 1200)).then(setPick).catch(() => setPick(null)),
      350)
    return () => clearTimeout(timer)
  }, [brief])
  const format = chosen || pick?.format
  return (
    <section className="card idea-start">
      <h2>Start from an idea</h2>
      <label>What should the video be about?
        <textarea rows={3} value={brief} maxLength={1200} onChange={(e) => { setBrief(e.target.value); recovery.backup(e.target.value) }}
          placeholder="Zara builds a robot to flip pancakes; Tiko is sure it will go wrong… / Explain how DNS works / Five facts about Mars" />
      </label>
      {recovery.notice}
      {pick?.why && <p className="muted">Recommended: {pick.why}{pick.cast?.length ? ' Its characters are selected for you.' : ''}</p>}
      <div className="create-paths">
        {FORMATS.map(([value, label, text]) => (
          <button key={value} type="button" aria-pressed={format === value}
            className={`card create-path ${format === value ? 'on' : ''}`} onClick={() => setChosen(value)}>
            <strong>{label}{pick?.format === value ? ' · recommended' : ''}</strong>
            <span>{text}</span>
          </button>
        ))}
      </div>
      <button type="button" className="btn" disabled={!brief.trim() || !format}
        onClick={() => onStart({ format, brief: brief.trim(), cast: pick?.cast || [] })}>Continue</button>
    </section>
  )
}
