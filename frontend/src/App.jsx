import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import History from './components/History.jsx'
import BrandKit from './components/BrandKit.jsx'
import BrandVoice from './components/BrandVoice.jsx'
import Audiences from './components/Audiences.jsx'
import Activity, { useActivity, useFinishNotifications } from './components/Activity.jsx'
import Ready from './components/Ready.jsx'
import IdeaStart from './components/IdeaStart.jsx'
import StoryStudio from './components/StoryStudio.jsx'
import CharacterStudio from './components/CharacterStudio.jsx'
import ExplainerStudio from './components/ExplainerStudio.jsx'
import Showcase from './components/Showcase.jsx'
import ReleaseWatch from './components/ReleaseWatch.jsx'
import VoiceLab from './components/VoiceLab.jsx'
import RevoicePanel from './components/RevoicePanel.jsx'
import ScriptShort from './components/ScriptShort.jsx'
import HealthBadge from './components/HealthBadge.jsx'
import JobList from './components/JobList.jsx'
import NewJob from './components/NewJob.jsx'
import Workspace from './components/Workspace.jsx'
import { isBusy } from './util.js'

const VOICE = 'brand-voice'
const KIT = 'brand-kit'
const AUDIENCE = 'audiences'
const SPEECH = 'your-voice'
const SCRIPT_SHORT = 'script-short'

const VIDEO_SHORTS = 'video-shorts'
const REVOICE = 'revoice'
const STORY = 'story'
const CHARACTERS = 'characters'
const EXPLAINER = 'explainer'
const SHOWCASE = 'showcase'
const RELEASE_WATCH = 'release-watch'
const ACTIVITY = 'activity'
const READY = 'ready'
const IDEA = 'idea'
const LEARN_VIDEO = 'learn-video'
const creationPages = [null, VIDEO_SHORTS, REVOICE, SCRIPT_SHORT, LEARN_VIDEO, EXPLAINER, IDEA, SHOWCASE, RELEASE_WATCH]

const STORY_BUSY = ['queued', 'running', 'editing']

function CreateHome({ onChoose, jobs, onDelete, onDraft, onStory, showCreate }) {
  const [drafts, setDrafts] = useState([])
  const [stories, setStories] = useState([])
  useEffect(() => { api.scriptDrafts().then(({ items }) => setDrafts(items)).catch(() => {}) }, [])
  useEffect(() => { api.stories().then(({ items }) => setStories(items)).catch(() => {}) }, [])
  const active = jobs.filter((job) => isBusy(job) || ['review', 'failed'].includes(job.status))
  const makingStories = stories.filter((story) => STORY_BUSY.includes(story.status))
  const storyName = (story) => story.result?.title || story.brief.slice(0, 50)
  return <div className="projects-home form">
    <div className="row-btns"><h2>Projects</h2>
      <details className="project-tools"><summary>Project tools</summary>
        <History revision={jobs.filter((job) => !isBusy(job)).map((job) => job.id).join(',')} />
      </details>
    </div>
    {showCreate && <>
    <h3 className="create-group">Start from a video</h3>
    <div className="create-paths">
      <button className="card create-path" onClick={() => onChoose(VIDEO_SHORTS)}>
        <strong>Make shorts from a video</strong>
        <span>Paste a YouTube link, upload a video, or record your screen or webcam.</span>
      </button>
      <button className="card create-path" onClick={() => onChoose(LEARN_VIDEO)}>
        <strong>Learn from a video</strong>
        <span>Study notes, chapters and a quiz from a long video.</span>
      </button>
      <button className="card create-path" onClick={() => onChoose(REVOICE)}>
        <strong>Re-voice a recording</strong>
        <span>Replace one sentence or narrate the entire recording in a saved voice.</span>
      </button>
    </div>
    <h3 className="create-group">Start from an idea</h3>
    <div className="create-paths">
      <button className="card create-path create-idea" onClick={() => onChoose(IDEA)}>
        <strong>Make a video from an idea</strong>
        <span>Describe it in a sentence: ClipForge suggests an animated story, a whiteboard explainer or a narrated
          short, and fills in the brief.</span>
      </button>
      <button className="card create-path" onClick={() => onChoose(SHOWCASE)}>
        <strong>Daily tool post</strong>
        <span>A character introduces one ClipForge tool a day: six Instagram slides and a caption.</span>
      </button>
      <button className="card create-path" onClick={() => onChoose(RELEASE_WATCH)}>
        <strong>Release Watch</strong>
        <span>GPU Uncle reacts to one AI release a day: a one-pager from official sources, researched by Claude Code
          or Codex.</span>
      </button>
    </div>
    <p className="small muted">Or open one directly:{' '}
      <button className="link-btn" onClick={() => onChoose(STORY)}>Animated story</button> ·{' '}
      <button className="link-btn" onClick={() => onChoose(EXPLAINER)}>Whiteboard explainer</button> ·{' '}
      <button className="link-btn" onClick={() => onChoose(SCRIPT_SHORT)}>Content Creation Studio</button></p>
    <h3 className="create-group">Your assets</h3>
    <div className="create-paths">
      <button className="card create-path" onClick={() => onChoose(CHARACTERS)}>
        <strong>Characters</strong>
        <span>Design an animated character from a description, or from photos of someone who agreed.</span>
      </button>
      <button className="card create-path" onClick={() => onChoose(SPEECH)}>
        <strong>Voices</strong>
        <span>Clone your voice from a few recordings, or pick a preset voice.</span>
      </button>
      <button className="card create-path" onClick={() => onChoose(KIT)}>
        <strong>Brand</strong>
        <span>Logo, colours, end card and the writing style of your posts.</span>
      </button>
    </div>
    </>}
    {(drafts.length > 0 || active.length > 0 || makingStories.length > 0) && <section className="card">
      <h3>Continue working</h3>
      <div className="row-btns">
        {drafts[0] && <button className="btn ghost" onClick={() => onDraft(drafts[0].id)}>
          Resume {drafts[0].title || 'latest draft'}
        </button>}
        {active.slice(0, 5).map((job) => <button key={job.id} className="btn ghost" onClick={() => onChoose(job.id)}>
          {job.title || job.source} · {job.status === 'review' ? 'Needs review' : job.status}
        </button>)}
        {makingStories.map((story) => <button key={story.id} className="btn ghost" onClick={() => onStory(story.id)}>
          Story: {storyName(story)} · {story.status === 'editing' ? 'editing' : `${Math.round((story.progress || 0) * 100)}%`}
        </button>)}
      </div>
    </section>}
    <details className="card project-list"><summary>Video projects · {jobs.length}</summary>
      {jobs.length ? <JobList jobs={jobs} selectedId={null} onSelect={onChoose} onDelete={onDelete} showHeading={false} />
        : <p className="muted">Your video projects appear here.</p>}
    </details>
    <details className="card project-list"><summary>Stories · {stories.length}</summary>
      <div className="form">{stories.map((story) => <button key={story.id} className="btn ghost"
        onClick={() => onStory(story.id)}>
        {storyName(story)} · {story.status}{story.result ? ` · ${story.result.seconds} s` : ''}
      </button>)}</div>
      {!stories.length && <p className="muted">Animated stories appear here.</p>}
    </details>
    <details className="card project-list"><summary>Script drafts · {drafts.length}</summary>
      <div className="form">{drafts.map((draft) => <button key={draft.id} className="btn ghost" onClick={() => onDraft(draft.id)}>
        {draft.title || draft.text.slice(0, 60) || 'Untitled draft'}
      </button>)}</div>
      {!drafts.length && <p className="muted">Saved script drafts appear here.</p>}
    </details>
  </div>
}

export default function App() {
  const [activity, reloadActivity] = useActivity()
  const busyCount = activity ? activity.items.length : 0
  const needCount = activity?.attention?.length || 0
  const [jobs, setJobs] = useState([])
  const [menuOpen, setMenuOpen] = useState(false)
  const [railCollapsed, setRailCollapsed] = useState(false)
  const [showCreate, setShowCreate] = useState(true)
  const [openDraftId, setOpenDraftId] = useState(null)
  const [openStoryId, setOpenStoryId] = useState(null)
  const [seed, setSeed] = useState(null)  // "Start from an idea" → the brief handed to the chosen screen
  const [selectedId, setSelectedId] = useState(null) // null = "new job" screen, VOICE = brand voice
  const [error, setError] = useState('')

  const [live, setLive] = useState(false) // event stream connected: it keeps `jobs` current

  const refresh = useCallback(async () => {
    try {
      setJobs(await api.listJobs())
      setError('')
    } catch (e) {
      setError(`Backend not reachable: ${e.message}`)
    }
  }, [])

  // Live updates over SSE: a snapshot, then every change (progress, edits, renders) as it happens.
  // EventSource reconnects by itself after an API restart; the snapshot it gets then resyncs everything.
  useEffect(() => {
    const es = new EventSource(api.eventsUrl())
    const upsert = (job) =>
      setJobs((jobs) => {
        const rest = jobs.filter((j) => j.id !== job.id)
        return [job, ...rest].sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
      })
    es.addEventListener('snapshot', (e) => {
      setJobs(JSON.parse(e.data))
      setLive(true)
      setError('')
    })
    es.addEventListener('job', (e) => upsert(JSON.parse(e.data)))
    es.addEventListener('deleted', (e) => {
      const { id } = JSON.parse(e.data)
      setJobs((jobs) => jobs.filter((j) => j.id !== id))
    })
    es.onerror = () => setLive(false)
    return () => es.close()
  }, [])

  // Without the stream: load once, and poll while anything is queued or running
  useEffect(() => {
    if (!live) refresh()
  }, [live, refresh])
  const active = jobs.some(isBusy)
  useEffect(() => {
    if (live || !active) return
    const t = setInterval(refresh, 1500)
    return () => clearInterval(t)
  }, [live, active, refresh])

  // After an action: the stream already delivers the change (in order) — a fetch could only race it
  const changed = useCallback(() => (live ? Promise.resolve() : refresh()), [live, refresh])

  const selected = jobs.find((j) => j.id === selectedId) || null

  const navigate = (id) => {
    setSelectedId(id)
    setOpenDraftId(null)
    setOpenStoryId(null)
    setSeed(null)  // a brief from "Start from an idea" applies to the screen it opened, once
    setMenuOpen(false)
  }

  const openActivity = (target) => {  // an Activity row → its screen
    if (target.screen === 'job') navigate(target.id)
    else if (target.screen === 'story') { navigate(STORY); setOpenStoryId(target.id) }
    else if (target.screen === 'explainer') navigate(EXPLAINER)
    else if (target.screen === 'characters') navigate(CHARACTERS)
    else if (target.screen === 'draft') { navigate(SCRIPT_SHORT); setOpenDraftId(target.id) }
  }

  useFinishNotifications(activity, openActivity)

  const onDelete = async (id) => {
    try {
      await api.deleteJob(id)
      if (id === selectedId) setSelectedId(null)
    } catch (e) {
      alert(`Could not delete job: ${e.message}`)
    }
    changed()
  }

  return (
    <div className="app">
      <header>
        <div className="brand">
          <span className="logo">✂</span>
          <div>
            <h1>ClipForge</h1>
            <p>Long video → Shorts + posts. 100% local.</p>
          </div>
        </div>
        <div className="header-actions">
          <HealthBadge />
          <button type="button" className="btn mobile-menu" aria-expanded={menuOpen} aria-controls="workspace-navigation"
            onClick={() => setMenuOpen((open) => !open)}>{menuOpen ? 'Close menu' : 'Menu'}</button>
        </div>
      </header>

      {error && <div className="banner error">{error}</div>}

      <main className={railCollapsed ? "rail-collapsed" : ""}>
        <aside id="workspace-navigation" className={menuOpen ? 'menu-open' : ''}
          onKeyDown={(event) => { if (event.key === 'Escape') setMenuOpen(false) }}>
          <button className="btn ghost rail-toggle" onClick={() => setRailCollapsed(true)}>Hide project rail</button>
          <button className={`voicebtn ${creationPages.includes(selectedId) || selected ? 'on' : ''}`}
            onClick={() => { navigate(null); setShowCreate(false) }}>Projects</button>
          <button className={`voicebtn ${selectedId === ACTIVITY ? 'on' : ''}`} onClick={() => navigate(ACTIVITY)}>
            Activity{busyCount ? <span className="badge">{busyCount}</span> : ''}
            {needCount ? <span className="badge attention" title="Needs you">{needCount}</span> : ''}</button>
          <button className={`voicebtn ${selectedId === STORY ? 'on' : ''}`} onClick={() => navigate(STORY)}>Stories</button>
          <button className={`voicebtn ${selectedId === CHARACTERS ? 'on' : ''}`} onClick={() => navigate(CHARACTERS)}>Characters</button>
          <button className={`voicebtn ${selectedId === SPEECH ? 'on' : ''}`} onClick={() => navigate(SPEECH)}>Voice Library</button>
          <button className={`voicebtn ${[VOICE, KIT, AUDIENCE].includes(selectedId) ? 'on' : ''}`} onClick={() => navigate(KIT)}>Brand</button>
          <button className={`voicebtn ${selectedId === READY ? 'on' : ''}`} onClick={() => navigate(READY)}>Ready to run?</button>
          {selectedId !== null && <JobList jobs={jobs} selectedId={selectedId} onSelect={navigate} onDelete={onDelete} />}
          <button className="newjob" onClick={() => { navigate(null); setShowCreate(true) }}>+ New project</button>
        </aside>
        <section className="detail">
          {railCollapsed && <button className="btn ghost rail-toggle" onClick={() => setRailCollapsed(false)}>Show project rail</button>}
          {[VOICE, KIT, AUDIENCE].includes(selectedId) && <nav className="row-btns brand-nav" aria-label="Brand settings">
            <button className="btn ghost" aria-pressed={selectedId === KIT} onClick={() => navigate(KIT)}>Visual identity</button>
            <button className="btn ghost" aria-pressed={selectedId === VOICE} onClick={() => navigate(VOICE)}>Writing style</button>
            <button className="btn ghost" aria-pressed={selectedId === AUDIENCE} onClick={() => navigate(AUDIENCE)}>Audiences</button>
          </nav>}
          {selectedId !== null && creationPages.includes(selectedId) &&
            <button className="btn sm ghost create-back" onClick={() => navigate(null)}>← Back to Projects</button>}
          {selectedId === IDEA ? (
            <IdeaStart onStart={(start) => {
              navigate({ story: STORY, explainer: EXPLAINER, studio: SCRIPT_SHORT }[start.format])
              setSeed({ ...start, at: Date.now() })
            }} />
          ) : selectedId === ACTIVITY ? (
            <Activity data={activity} onOpen={openActivity} onDismissed={reloadActivity} onChanged={reloadActivity} />
          ) : selectedId === READY ? (
            <Ready />
          ) : selectedId === STORY ? (
            <StoryStudio openId={openStoryId} seed={seed?.format === 'story' ? seed : null} />
          ) : selectedId === CHARACTERS ? (
            <CharacterStudio />
          ) : selectedId === SHOWCASE ? (
            <Showcase />
          ) : selectedId === RELEASE_WATCH ? (
            <ReleaseWatch />
          ) : selectedId === EXPLAINER ? (
            <ExplainerStudio seed={seed?.format === 'explainer' ? seed : null} />
          ) : selectedId === VOICE ? (
            <BrandVoice />
          ) : selectedId === AUDIENCE ? (
            <Audiences />
          ) : selectedId === SPEECH ? (
            <VoiceLab onRevoice={() => navigate(REVOICE)} />
          ) : selectedId === KIT ? (
            <BrandKit />
          ) : selectedId === SCRIPT_SHORT ? (
            <ScriptShort openDraftId={openDraftId} seed={seed?.format === 'studio' ? seed : null} />
          ) : selectedId === REVOICE ? (
            <div className="revoice-workspace"><RevoicePanel onVoiceLibrary={() => navigate(SPEECH)} /></div>
          ) : selected ? (
            <Workspace key={selected.id} job={selected} onChanged={changed} />
          ) : selectedId === VIDEO_SHORTS || selectedId === LEARN_VIDEO ? (
            <NewJob key={selectedId} purpose={selectedId === LEARN_VIDEO ? 'learn' : 'create'}
              onCreated={(job) => {
                setSelectedId(job.id)
                changed()
              }}
              onOpen={navigate}
            />
          ) : <CreateHome onChoose={navigate} jobs={jobs} onDelete={onDelete} showCreate={showCreate}
            onDraft={(id) => { navigate(SCRIPT_SHORT); setOpenDraftId(id) }}
            onStory={(id) => { navigate(STORY); setOpenStoryId(id) }} />}
        </section>
      </main>
    </div>
  )
}
