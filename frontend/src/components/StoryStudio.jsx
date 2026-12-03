import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Brief + cast → a checked vertical short, made in the background (backend story_job.py).
const MOTIONS = [
  ['ltx', 'AI motion (LTX, ~20 s per shot)'],
  ['wan', 'AI motion (Wan 2.2, best, ~4 min per shot)'],
  ['parallax', 'Depth parallax (stills, fast)'],
  ['push', 'Slow push (stills, fastest)'],
]
const CHECK_NAMES = { cast: 'right character', eyeline: 'eyeline', motion: 'movement', captions: 'captions on a face',
  jumps: 'unplanned cut', loudness: 'loudness', true_peak: 'peaks', identity: 'keyframe match' }

function Result({ story }) {
  const result = story.result || {}
  const failed = Object.entries(result.failed || {})
  return (
    <div className="story-result">
      <video src={api.storyFile(story.id, 'short.mp4')} controls playsInline className="story-video" />
      <div>
        <h3>{result.title || 'Story'}</h3>
        <p className="muted">{result.seconds} s · {result.words} words · {result.shots} shots · made in
          {' '}{Math.round((result.make_seconds || 0) / 60)} min</p>
        <p>{failed.length === 0 ? '✓ Every shot passed its checks.'
          : `Needs a look: ${failed.map(([name, count]) => `${CHECK_NAMES[name] || name} (${count})`).join(', ')}`}</p>
        <img src={api.storyFile(story.id, 'contact.jpg')} alt="One frame per shot" className="story-contact" />
        <p><a href={api.storyFile(story.id, 'short.mp4')} download>Download the short</a></p>
      </div>
    </div>
  )
}

export default function StoryStudio() {
  const [cast, setCast] = useState([])
  const [chosen, setChosen] = useState([])
  const [brief, setBrief] = useState('')
  const [motion, setMotion] = useState('ltx')
  const [music, setMusic] = useState(true)
  const [lipsync, setLipsync] = useState(false)
  const [expressive, setExpressive] = useState(false)
  const [stories, setStories] = useState([])
  const [open, setOpen] = useState(null)
  const [error, setError] = useState('')

  const refresh = () => api.stories().then((data) => setStories(data.items)).catch(() => {})
  useEffect(() => { api.cast().then((data) => setCast(data.items)).catch((e) => setError(e.message)); refresh() }, [])
  const busy = stories.some((story) => ['queued', 'running'].includes(story.status))
  useEffect(() => {
    if (!busy) return undefined
    const timer = setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [busy])

  const toggle = (id) => setChosen((items) => items.includes(id) ? items.filter((item) => item !== id)
    : items.length >= 4 ? items : [...items, id])
  const start = async () => {
    setError('')
    try {
      const story = await api.startStory({ brief: brief.trim(), cast: chosen, motion, music, lipsync, expressive })
      setOpen(story.id)
      await refresh()
    } catch (e) { setError(e.message) }
  }
  const current = stories.find((story) => story.id === open) || stories[0]

  return (
    <div className="story-studio">
      <section className="card">
        <h2>Story</h2>
        <p className="muted">Describe a moment, pick the characters, and ClipForge writes the dialogue, plans the shots,
          generates and animates them, records the voices and checks every shot.</p>
        <label>Brief<textarea rows={3} value={brief} maxLength={1200} onChange={(e) => setBrief(e.target.value)}
          placeholder="A daughter and her father meet in the kitchen at night; she left home years ago…" /></label>
        <div className="story-cast" role="group" aria-label="Characters">
          {cast.map((member) => (
            <button type="button" key={member.id} aria-pressed={chosen.includes(member.id)}
              className={`story-member ${chosen.includes(member.id) ? 'on' : ''}`} onClick={() => toggle(member.id)}
              title={member.description}>
              {member.images?.[0] ? <img src={api.scriptImage(member.images[0])} alt="" /> : <span className="story-blank" />}
              <span>{member.name}</span>
            </button>
          ))}
        </div>
        <div className="row-btns story-options">
          <label>Motion <select value={motion} onChange={(e) => setMotion(e.target.value)}>
            {MOTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <label><input type="checkbox" checked={music} onChange={(e) => setMusic(e.target.checked)} /> Score</label>
          <label><input type="checkbox" checked={lipsync} disabled={!['ltx', 'wan'].includes(motion)}
            onChange={(e) => setLipsync(e.target.checked)} /> Lip-sync (experimental)</label>
          <label><input type="checkbox" checked={expressive} onChange={(e) => setExpressive(e.target.checked)} />
            {' '}Expressive voices</label>
        </div>
        <button type="button" className="btn" disabled={!brief.trim() || chosen.length === 0}
          onClick={start}>Make the story</button>
        {error && <p className="banner error">{error}</p>}
      </section>

      {current && <section className="card">
        {['queued', 'running'].includes(current.status) && <div>
          <p><strong>{current.message}</strong></p>
          <progress value={current.progress || 0} max={1} style={{ width: '100%' }} />
          <p className="muted">You can leave this page; the story keeps going.</p>
        </div>}
        {current.status === 'failed' && <p className="banner error">This story stopped: {current.error}</p>}
        {current.status === 'done' && <Result story={current} />}
      </section>}

      {stories.length > 0 && <section className="card">
        <h3>Your stories</h3>
        <ul className="story-list">
          {stories.map((story) => (
            <li key={story.id}>
              <button type="button" className="btn ghost" onClick={() => setOpen(story.id)}>
                {story.result?.title || story.brief.slice(0, 60)} — {story.status}
                {story.result ? ` · ${story.result.seconds} s` : ''}</button>
            </li>
          ))}
        </ul>
      </section>}
    </div>
  )
}
