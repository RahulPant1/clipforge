import { useEffect, useState } from 'react'
import { api } from '../api.js'
import History from './History.jsx'
import MediaCard from './MediaCard.jsx'
import { isBusy } from '../util.js'
import { useRecent, when } from '../recent.js'
import {
  CHARACTERS, EXPLAINER, IDEA, KIND_PART, LEARN_VIDEO, PART_INFO, RELEASE_WATCH, REVOICE, SCRIPT_SHORT, TEEN_TAAL, DAILY_DOSE, MEDIUM_DRAFTS,
  SPEECH, STORY, VIDEO_SHORTS,
} from '../parts.js'

const STORY_BUSY = ['queued', 'running', 'editing']
const storyName = (story) => story.result?.title || story.brief.slice(0, 50)
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** What each part has (fetched only for parts that are on). */
function useOverview(enabled) {
  const [data, setData] = useState({ stories: [], drafts: [], explainers: [], voices: [], cadence: null, episodes: [] })
  const on = enabled.join(',')
  useEffect(() => {
    const parts = on.split(',')
    if (parts.includes('create')) {
      api.stories().then(({ items }) => setData((d) => ({ ...d, stories: items }))).catch(() => {})
      api.scriptDrafts().then(({ items }) => setData((d) => ({ ...d, drafts: items }))).catch(() => {})
      api.explainers().then((r) => setData((d) => ({ ...d, explainers: r.items || r.explainers || [] }))).catch(() => {})
    }
    if (parts.includes('voice')) api.voices().then(({ voices }) => setData((d) => ({ ...d, voices }))).catch(() => {})
    if (parts.includes('social')) {
      api.releaseWatch().then(({ cadence }) => setData((d) => ({ ...d, cadence }))).catch(() => {})
      api.podcastEpisodes().then(({ episodes }) => setData((d) => ({ ...d, episodes }))).catch(() => {})
    }
  }, [on])
  return data
}

function status(part, jobs, data) {
  if (part === 'clips') {
    const bits = []
    const busy = jobs.filter(isBusy).length
    const review = jobs.filter((job) => job.status === 'review').length
    const failed = jobs.filter((job) => job.status === 'failed').length
    if (busy) bits.push(`${busy} running`)
    if (review) bits.push(`${review} to review`)
    if (failed) bits.push(`${failed} failed`)
    return bits.join(' · ') || plural(jobs.length, 'video project')
  }
  if (part === 'create') {
    const making = data.stories.filter((story) => STORY_BUSY.includes(story.status)).length
    return [making ? `${making} story being made` : '', plural(data.stories.length, 'story', 'stories'),
      plural(data.explainers.length, 'explainer'), plural(data.drafts.length, 'script draft')].filter(Boolean).join(' · ')
  }
  if (part === 'voice') return plural(data.voices.length, 'saved voice')
  const next = data.cadence?.next
  const watch = next === 'post_waiting' ? 'Release Watch: a post is waiting'
    : next === 'done_today' ? 'Release Watch: posted today'
      : next ? 'Release Watch: ready for the next one' : 'Release Watch'
  return [watch, data.episodes.length ? `Podcast Stories: ${plural(data.episodes.length, 'episode')}` : ''].filter(Boolean).join(' · ')
}

/** The first screen: one tile per part that is on, then what you were working on. */
export function Home({ enabled, jobs, activity, onPart, onOpen }) {
  const data = useOverview(enabled)
  const recent = useRecent(enabled, jobs)
  const needs = {}
  for (const item of activity?.attention || []) {
    const part = KIND_PART[item.kind]
    if (part) needs[part] = (needs[part] || 0) + 1
  }
  return <div className="projects-home form">
    <h2>Home</h2>
    <div className="part-tiles">
      {enabled.map((part) => <button key={part} className="card part-tile" onClick={() => onPart(part)}>
        <span className="part-icon" aria-hidden="true">{PART_INFO[part].icon}</span>
        <strong>{PART_INFO[part].label}{needs[part] ? <span className="badge attention" title="Needs you">{needs[part]}</span> : ''}</strong>
        <span>{PART_INFO[part].blurb}</span>
        <span className="part-status">{status(part, jobs, data)}</span>
      </button>)}
    </div>
    {recent.length > 0 && <section className="card">
      <h3>Recent</h3>
      <ul className="recent-list">
        {recent.map((item) => <li key={item.key}>
          {item.thumb ? <img className="recent-thumb" alt="" loading="lazy" src={item.thumb} onError={(e) => { e.target.style.visibility = 'hidden' }} />
            : <span className="recent-thumb" />}
          <span><span className="badge muted">{item.kind}</span> {item.title}</span>
          <span className="small muted">{item.status ? `${item.status} · ` : ''}{when(item.at)}</span>
          <button className="btn ghost sm" onClick={() => onOpen(item.open)}>Open</button>
        </li>)}
      </ul>
    </section>}
    <p className="small muted">Switch parts you don't use off in Settings: they are hidden, nothing is deleted.</p>
  </div>
}

const storyCard = (story, onOpen) => {
  const v = story.result?.version || story.finished || ''
  const done = story.status === 'done' && story.result
  return <MediaCard key={story.id} title={storyName(story)} onOpen={() => onOpen(story.id)}
    thumb={`${api.storyFile(story.id, 'shot-1.png')}?v=${v}`} video={done ? `${api.storyFile(story.id, 'short.mp4')}?v=${v}` : null}
    sub={`${story.status}${story.result ? ` · ${story.result.seconds} s` : ''}`} />
}

const explainerCard = (item, onOpen) => <MediaCard key={item.id} wide={item.landscape} title={item.title || 'Explainer'}
  thumb={item.status === 'done' ? `/api/explainers/${item.id}/poster?v=${item.edits || 0}` : null}
  video={item.status === 'done' ? `${api.explainerVideo(item.id)}?v=${item.edits || 0}` : null}
  sub={`${item.status}${item.result?.seconds ? ` · ${item.result.seconds} s` : ''}`}
  onOpen={() => onOpen({ screen: 'explainer', id: item.id })} />

const jobCard = (job, onChoose, onDelete) => {
  const first = job.clips.find((clip) => clip.cover || clip.file)
  const rendered = job.clips.filter((clip) => clip.file).length
  return <MediaCard key={job.id} title={job.title || job.source} onOpen={() => onChoose(job.id)}
    thumb={first?.cover ? api.fileUrl(job.id, first.cover, job.updated_at) : null}
    video={first?.file ? api.fileUrl(job.id, first.file, job.updated_at) : null}
    sub={isBusy(job) ? `${job.status} · ${job.message || job.stage || ''}` : job.status === 'review' ? 'needs review'
      : `${job.status}${rendered ? ` · ${rendered} shorts` : ''}`}
    onDelete={isBusy(job) ? null : () => confirm('Delete this video project and its files?') && onDelete(job.id)} />
}

function Card({ title, text, onClick, className = '' }) {
  return <button className={`card create-path ${className}`} onClick={onClick}><strong>{title}</strong><span>{text}</span></button>
}

/** A part's own start page: what you can start there and its saved projects. */
export function PartHome({ part, jobs, onChoose, onDelete, onDraft, onStory, onOpen }) {
  const data = useOverview([part])
  const info = PART_INFO[part]
  return <div className="projects-home form">
    <div className="row-btns"><h2>{info.icon} {info.label}</h2>
      {part === 'clips' && <History revision={jobs.filter((job) => !isBusy(job)).map((job) => job.id).join(',')} />}
    </div>
    <p className="muted">{info.blurb}</p>
    {part === 'clips' && <>
      <h3 className="section-head">Start new</h3>
      <div className="create-paths">
        <Card title="Make shorts from a video" onClick={() => onChoose(VIDEO_SHORTS)}
          text="Paste a YouTube link, upload a video, or record your screen or webcam. Find videos and Batch are there too." />
        <Card title="Study notes from a video" onClick={() => onChoose(LEARN_VIDEO)}
          text="Study notes, chapters and a quiz from a long video." />
      </div>
      <h3 className="section-head">Your work</h3>
      <details className="card project-list" open><summary>Video projects · {jobs.length}</summary>
        {jobs.length ? <div className="story-grid">{jobs.map((job) => jobCard(job, onChoose, onDelete))}</div>
          : <p className="muted">No video projects yet. Start with <strong>Make shorts from a video</strong> above: paste a YouTube link or upload a file.</p>}
      </details>
    </>}
    {part === 'create' && <>
      <h3 className="section-head">Start new</h3>
      <div className="create-paths">
        <Card className="create-idea" title="Make a video from an idea" onClick={() => onChoose(IDEA)}
          text="Describe it in a sentence: ClipForge suggests an animated story, a whiteboard explainer or a narrated short, and fills in the brief." />
        <Card title="Animated story" onClick={() => onChoose(STORY)} text="A brief and a cast in, a checked vertical short out." />
        <Card title="Whiteboard explainer" onClick={() => onChoose(EXPLAINER)} text="A hand draws each idea while the narration plays." />
        <Card title="Narrated short" onClick={() => onChoose(SCRIPT_SHORT)} text="Your script read by a voice, over B-roll or generated pictures." />
        <Card title="Characters" onClick={() => onChoose(CHARACTERS)}
          text="Design an animated character from a description, or from photos of someone who agreed." />
      </div>
      <h3 className="section-head">Your work</h3>
      <details className="card project-list" open={data.stories.length > 0}><summary>Stories · {data.stories.length}</summary>
        <div className="story-grid">{data.stories.map((story) => storyCard(story, onStory))}</div>
        {!data.stories.length && <p className="muted">No stories yet. Pick <strong>Animated story</strong> above: write a one-line brief and choose a cast.</p>}
      </details>
      <details className="card project-list" open={data.explainers.length > 0}><summary>Explainers · {data.explainers.length}</summary>
        <div className="story-grid">{data.explainers.map((item) => explainerCard(item, onOpen))}</div>
        {!data.explainers.length && <p className="muted">No explainers yet. Pick <strong>Whiteboard explainer</strong> above and type a topic.</p>}
      </details>
      <details className="card project-list"><summary>Script drafts · {data.drafts.length}</summary>
        <div className="form">{data.drafts.map((draft) => <button key={draft.id} className="btn ghost" onClick={() => onDraft(draft.id)}>
          {draft.title || draft.text.slice(0, 60) || 'Untitled draft'}
        </button>)}</div>
        {!data.drafts.length && <p className="muted">No drafts yet. A <strong>Narrated short</strong> you start is saved here as you work.</p>}
      </details>
    </>}
    {part === 'voice' && <><h3 className="section-head">Start new</h3><div className="create-paths">
      <Card title="Voice Library" onClick={() => onChoose(SPEECH)}
        text={`Clone your voice from a few recordings, or pick a preset voice. ${plural(data.voices.length, 'saved voice')}.`} />
      <Card title="Re-voice a recording" onClick={() => onChoose(REVOICE)}
        text="Replace one sentence or narrate the entire recording in a saved voice." />
    </div></>}
    {part === 'social' && <>
      {data.cadence && <div className={`rw-cadence ${data.cadence.next === 'research' ? '' : 'wait'}`}>{data.cadence.message}</div>}
      <h3 className="section-head">Start new</h3>
      <div className="create-paths">
        <Card title="Release Watch" onClick={() => onChoose(RELEASE_WATCH)}
          text="GPU Uncle reacts to one AI release a day: a one-pager from official sources, plus a Medium article you write." />
        <Card title="Daily Dose" onClick={() => onChoose(DAILY_DOSE)}
          text="Light India news and fun facts as a daily carousel, told by your desi cast in Hinglish: its own heading every day." />
        {/* Daily tool post (SHOWCASE) is hidden until the user wants posts about ClipForge itself */}
        <Card title="Podcast Stories" onClick={() => onChoose(TEEN_TAAL)}
          text="Episodes → stories, letters and anecdotes in Hindi and English, with Medium drafts." />
        <Card title="Medium drafts" onClick={() => onChoose(MEDIUM_DRAFTS)}
          text="Your stories and poems for Medium, drafted in your voice: read, edit, fill in your details, copy to Medium." />
      </div>
    </>}
  </div>
}

/** Settings → Parts: switch parts on or off (nothing is deleted). */
export function PartsSettings({ parts, onChanged }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const toggle = (part, on) => {
    setBusy(part); setError('')
    api.saveParts({ [part]: on }).then(({ parts: list }) => onChanged(list)).catch((e) => setError(e.message))
      .finally(() => setBusy(''))
  }
  return <div className="form">
    <h2>Settings</h2>
    <section className="card form">
      <h3>Parts</h3>
      <p className="small muted">A part you switch off disappears from Home and the rail, its checks leave Ready to run?
        and its "Needs you" items leave Activity. Its background clock pauses (the watched folder for Clips, planned
        story edits for Create). Nothing is deleted: switch it back on and everything is there. Work already running
        still finishes.</p>
      {(parts || []).map((part) => <label key={part.id} className="inline part-switch">
        <input type="checkbox" checked={part.on} disabled={!!busy} onChange={(e) => toggle(part.id, e.target.checked)} />
        <span><strong>{PART_INFO[part.id]?.icon} {part.label}</strong> <span className="muted">{part.blurb}</span></span>
      </label>)}
      {error && <div className="banner error">{error}</div>}
    </section>
  </div>
}
