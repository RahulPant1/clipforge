import OutputControls, { editSection } from './OutputControls.jsx'
import { useRecovery } from './Recovery.jsx'
import { useEffect, useState } from 'react'
import { api } from '../api.js'
import ReportProblem from './ReportProblem.jsx'
import { StopButton } from './Activity.jsx'
import { ReadyNotice } from './Ready.jsx'
import StoryEditor from './StoryEditor.jsx'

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
  const version = `?v=${story.edits || 0}`
  return (
    <div className="story-result">
      <video src={api.storyFile(story.id, 'short.mp4') + version} controls playsInline className="story-video" />
      <div>
        <h3>{result.title || 'Story'}</h3>
        <p className="muted">{result.seconds} s{result.target_seconds ? ` (aimed at ${result.target_seconds} s)` : ''} · {result.words} words · {result.shots} shots · made in
          {' '}{Math.round((result.make_seconds || 0) / 60)} min</p>
        <p>{failed.length === 0 ? '✓ Every shot passed its checks.'
          : `Needs a look: ${failed.map(([name, count]) => `${CHECK_NAMES[name] || name} (${count})`).join(', ')}`}</p>
        {result.talking === 's2v' && <p className="muted">🗣 {result.talking_shots} talking shot(s) driven by the
          voice (lips, head and gestures).</p>}
        {result.talking === 'mouth' && result.talking_note && <p className="muted">Talking shots used quick
          lips from the voice: {result.talking_note}</p>}
        {(result.identity_check || []).length > 0 && <p>Character may have drifted in shot
          {' '}{result.identity_check.map((item) => item.shot).join(', ')}: worth a look.</p>}
        <img src={api.storyFile(story.id, 'contact.jpg') + version} alt="One frame per shot"
          className="story-contact" />
        <OutputControls src={api.storyFile(story.id, 'short.mp4') + version} label="Download video"
          edit={result.shots ? () => editSection('story-editor') : undefined} />
      </div>
    </div>
  )
}

// One choice instead of motion / talking / draft (backend story_job.PRESETS); Custom shows the options themselves.
const QUALITIES = [
  ['best', 'Best', 'Quick draft first, then AI motion and voice-driven talking shots (slow: an hour or more)'],
  ['balanced', 'Balanced', 'Quick draft first, then AI motion with lips moved by the voice (about 10–20 min)'],
  ['fast', 'Fast', 'Camera moves and quick lips only (minutes)'],
  ['custom', 'Custom', 'Choose motion, talking shots and the draft yourself'],
]

export default function StoryStudio({ openId = null, seed = null }) {
  const [cast, setCast] = useState([])
  const [chosen, setChosen] = useState([])
  const [brief, setBrief] = useState('')
  const recovery = useRecovery('story', '', setBrief)
  const [quality, setQuality] = useState('best')
  useEffect(() => {  // started from "Start from an idea": its brief and the characters it names
    if (!seed) return
    setBrief(seed.brief || '')
    if (seed.cast?.length) setChosen(seed.cast.slice(0, 4))
  }, [seed])
  const [motion, setMotion] = useState('ltx')
  const [music, setMusic] = useState(true)
  const [expressive, setExpressive] = useState(false)
  const [templates, setTemplates] = useState([])
  const [talking, setTalking] = useState('auto')
  const [seconds, setSeconds] = useState('')
  const [draft, setDraft] = useState(true)
  const [s2vProblem, setS2vProblem] = useState(null)
  const [estimate, setEstimate] = useState(null)
  const [template, setTemplate] = useState('dialogue')
  const [shows, setShows] = useState([])
  const [show, setShow] = useState('')
  const [newShow, setNewShow] = useState(null)
  const [stories, setStories] = useState([])
  const [open, setOpen] = useState(openId)
  useEffect(() => { if (openId) setOpen(openId) }, [openId])  // opened from Home / Create
  const [error, setError] = useState('')

  const [sounds, setSounds] = useState([])
  const [looks, setLooks] = useState([])
  const [faces, setFaces] = useState([])
  const refresh = () => api.stories().then((data) => { setStories(data.items); setSounds(data.sounds || []); setFaces(data.expressions || []); setLooks(data.looks || []) })
    .catch(() => {})
  const loadShows = () => api.series().then((data) => setShows(data.items)).catch(() => {})
  useEffect(() => {
    api.cast().then((data) => setCast(data.items)).catch((e) => setError(e.message))
    api.storyTemplates().then((data) => { setTemplates(data.items); setS2vProblem(data.s2v) }).catch(() => {})
    loadShows()
    refresh()
  }, [])
  const format = templates.find((item) => item.id === template)
  const series = shows.find((item) => item.id === show)
  const episode = series ? Math.max(0, ...series.episodes.map((item) => item.number)) + 1 : null
  const pickShow = (ident) => {
    setShow(ident)
    const chosenShow = shows.find((item) => item.id === ident)
    if (chosenShow) { setChosen(chosenShow.cast); setTemplate(chosenShow.template) }
  }
  const saveShow = async () => {
    setError('')
    try {
      const made = await api.createSeries({ name: newShow.name.trim(), logline: newShow.logline.trim(),
        cast: chosen, template })
      await loadShows()
      setShow(made.id)
      setNewShow(null)
    } catch (e) { setError(e.message) }
  }
  const busy = stories.some((story) => ['queued', 'running', 'editing'].includes(story.status))
  useEffect(() => { if (!busy) loadShows() }, [busy])
  useEffect(() => {
    if (!busy) return undefined
    const timer = setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [busy])

  useEffect(() => {  // how long it will take here, from past stories' timings (debounced: the brief may say "20 s")
    const params = { cast_size: Math.max(1, chosen.length), brief: brief.slice(0, 1200), motion, music, expressive }
    if (seconds) params.seconds = seconds
    const way = quality === 'custom' ? { talking, draft } : { quality }
    const timer = setTimeout(() => Promise.all([api.storyEstimate({ ...params, ...way }),
      api.storyEstimate({ ...params, talking: 'mouth' })])
      .then(([chosenWay, quick]) => setEstimate({ ...chosenWay, quick: quick.minutes })).catch(() => setEstimate(null)), 400)
    return () => clearTimeout(timer)
  }, [chosen.length, brief, seconds, talking, motion, music, expressive, draft, quality])

  const toggle = (id) => setChosen((items) => items.includes(id) ? items.filter((item) => item !== id)
    : items.length >= 4 ? items : [...items, id])
  const start = async () => {
    setError('')
    try {
      const story = await api.startStory({ brief: brief.trim(), cast: chosen, motion, music, expressive,
        template, series: show || undefined, talking, seconds: seconds ? Number(seconds) : undefined, draft,
        quality: quality === 'custom' ? undefined : quality })
      recovery.discard()
      setOpen(story.id)
      await refresh()
    } catch (e) { setError(e.message) }
  }
  const current = stories.find((story) => story.id === open) || stories[0]

  return (
    <div className="story-studio">
      <ReadyNotice areas={['machine', 'video', 'story', 'voice']} />
      <section className="card">
        <h2>Story</h2>
        <p className="muted">Describe a moment, pick the characters, and ClipForge writes the dialogue, plans the shots,
          generates and animates them, records the voices and checks every shot.</p>
        <div className="row-btns story-options">
          <label>Format <select value={template} onChange={(e) => setTemplate(e.target.value)} disabled={!!series}>
            {templates.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          <label>Series <select value={show} onChange={(e) => e.target.value === 'new' ? setNewShow({ name: '',
            logline: '' }) : pickShow(e.target.value)}>
            <option value="">One-off story</option>
            {shows.map((item) => <option key={item.id} value={item.id}>{item.name} ({item.episodes.length} ep.)</option>)}
            <option value="new">＋ New series…</option></select></label>
        </div>
        {format && <p className="muted">{format.description}</p>}
        {series && <p className="muted">Episode {episode} of <strong>{series.name}</strong>
          {series.logline ? ` — ${series.logline}` : ''}. Same sets and theme music as earlier episodes; the writer
          knows what happened before.</p>}
        {newShow && <div className="card story-new-show">
          <label>Series name <input value={newShow.name} maxLength={80}
            onChange={(e) => setNewShow({ ...newShow, name: e.target.value })} /></label>
          <label>What it's about <input value={newShow.logline} maxLength={400} placeholder="Zara invents things; Tiko has to test them"
            onChange={(e) => setNewShow({ ...newShow, logline: e.target.value })} /></label>
          <p className="muted">Uses the characters picked below and the format above.</p>
          <div className="row-btns">
            <button type="button" className="btn" disabled={!newShow.name.trim() || chosen.length === 0}
              onClick={saveShow}>Create series</button>
            <button type="button" className="btn ghost" onClick={() => setNewShow(null)}>Cancel</button>
          </div>
        </div>}
        {recovery.notice}
        <label>Brief<textarea rows={3} value={brief} maxLength={1200} onChange={(e) => { setBrief(e.target.value); recovery.backup(e.target.value) }}
          placeholder="A daughter and her father meet in the kitchen at night; she left home years ago…" /></label>
        {new Set(cast.filter((m) => chosen.includes(m.id) && m.design).map((m) => m.style)).size > 1 &&
          <p className="warn small">These characters are drawn in different styles (e.g. 3D and flat 2D): they will
            look odd side by side in one shot.</p>}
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
          <label title={QUALITIES.find(([value]) => value === quality)[2]}>Quality <select value={quality}
            onChange={(e) => setQuality(e.target.value)}>
            {QUALITIES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <label title="The writer aims at this length and rewrites a draft that runs over or short">Length
            {' '}<select value={seconds} onChange={(e) => setSeconds(e.target.value)}>
              <option value="">From the brief (else 20 s)</option>
              {[15, 20, 30, 45].map((s) => <option key={s} value={s}>{s} s</option>)}</select></label>
          <label><input type="checkbox" checked={music} onChange={(e) => setMusic(e.target.checked)} /> Score</label>
          <label><input type="checkbox" checked={expressive} onChange={(e) => setExpressive(e.target.checked)} />
            {' '}Expressive voices</label>
        </div>
        <p className="muted small">{QUALITIES.find(([value]) => value === quality)[2]}
          {quality === 'best' && s2vProblem ? `. Voice-driven talking shots can't run here (${s2vProblem}): quick lips from the voice instead.` : ''}</p>
        {quality === 'custom' && <div className="row-btns story-options">
          <label>Motion <select value={motion} onChange={(e) => setMotion(e.target.value)}>
            {MOTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <label>Talking shots <select value={talking} onChange={(e) => setTalking(e.target.value)}
            disabled={!['ltx', 'wan'].includes(motion)}
            title={s2vProblem || 'The voice drives lips, head and gestures (Wan S2V): about 4 minutes per second of dialogue'}>
            <option value="auto">{s2vProblem ? 'Quick (S2V unavailable)' : 'Natural (voice-driven, slow)'}</option>
            {!s2vProblem && <option value="key">Key lines voice-driven, the rest quick</option>}
            <option value="mouth">Quick (lips from the voice)</option></select></label>
          <label title="Camera moves and quick lips first (minutes); render the slow AI motion once the story is right">
            <input type="checkbox" checked={draft} onChange={(e) => setDraft(e.target.checked)} /> Quick draft first</label>
        </div>}
        <button type="button" className="btn" disabled={!brief.trim() || chosen.length === 0}
          onClick={start}>{series ? `Make episode ${episode}` : 'Make the story'}</button>
        {estimate && <p className="muted small" title={'From stories made on this laptop (WSL at 12 GB)'
          + (estimate.basis ? ` and ${estimate.basis} recent one(s)` : '')}>
          ⏱ {estimate.draft ? 'Draft in about' : 'About'} {estimate.minutes[0]}–{estimate.minutes[1]} min for a
          {' '}{estimate.seconds} s story: {estimate.shots} shots
          {estimate.draft
            ? `. The final version afterwards: about ${estimate.final_minutes[0]}–${estimate.final_minutes[1]} min`
              + (estimate.talking === 's2v' ? ` (${estimate.talking_shots} voice-driven talking shots).` : '.')
            : estimate.talking === 's2v'
            ? `, ${estimate.talking_shots} voice-driven talking shots (~${estimate.per_talking_shot} min each). `
              + `Quick (lips from the voice) would take ${estimate.quick[0]}–${estimate.quick[1]} min.`
            : '.'}
        </p>}
        {error && <p className="banner error">{error}</p>}
      </section>

      {current && <section className="card">
        {['queued', 'running'].includes(current.status) && <div>
          <p><strong>{current.message}</strong></p>
          <progress value={current.progress || 0} max={1} style={{ width: '100%' }} />
          <p className="muted">You can leave this page; the story keeps going.{' '}
            <StopButton kind="story" id={current.id} running={current.status === 'running'} /></p>
        </div>}
        {current.status === 'failed' && (current.stopped ? <p className="banner">You stopped this story.</p>
          : <p className="banner error">This story stopped: {current.error}
          {' '}<ReportProblem kind="story" id={current.id} /></p>)}
        {['done', 'editing'].includes(current.status) && current.result && <>
          <Result story={current} />
          <StoryEditor story={current} cast={cast} sounds={sounds} faces={faces} looks={looks} s2vProblem={s2vProblem}
            onChanged={refresh} />
          <p className="muted small">Something looks wrong? <ReportProblem kind="story" id={current.id} /></p>
        </>}
      </section>}

      {stories.length > 0 && <section className="card">
        <h3>Your stories</h3>
        <ul className="story-list">
          {stories.map((story) => (
            <li key={story.id}>
              <button type="button" className="btn ghost" onClick={() => setOpen(story.id)}>
                {story.options?.series && shows.find((item) => item.id === story.options.series)
                  ? `${shows.find((item) => item.id === story.options.series).name} · ` : ''}
                {story.result?.title || story.brief.slice(0, 60)} — {story.status}
                {story.result ? ` · ${story.result.seconds} s` : ''}</button>
            </li>
          ))}
        </ul>
      </section>}
    </div>
  )
}
