import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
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
import TeenTaal from './components/TeenTaal.jsx'
import VoiceLab from './components/VoiceLab.jsx'
import RevoicePanel from './components/RevoicePanel.jsx'
import ScriptShort from './components/ScriptShort.jsx'
import HealthBadge from './components/HealthBadge.jsx'
import JobList from './components/JobList.jsx'
import NewJob from './components/NewJob.jsx'
import Workspace from './components/Workspace.jsx'
import { Home, PartHome, PartsSettings } from './components/Home.jsx'
import {
  ACTIVITY, AUDIENCE, CHARACTERS, EXPLAINER, IDEA, KIT, LEARN_VIDEO, PART_INFO, PART_SCREENS, READY, RELEASE_WATCH,
  REVOICE, SCRIPT_SHORT, SETTINGS, SHOWCASE, SPEECH, STORY, TEEN_TAAL, VIDEO_SHORTS, VOICE, enabledParts, partFor,
} from './parts.js'
import { isBusy } from './util.js'

export default function App() {
  const [activity, reloadActivity] = useActivity()
  const busyCount = activity ? activity.items.length : 0
  const needCount = activity?.attention?.length || 0
  const [jobs, setJobs] = useState([])
  const [menuOpen, setMenuOpen] = useState(false)
  const [railCollapsed, setRailCollapsed] = useState(false)
  const [part, setPart] = useState(null)  // null = Home (the four tiles); else the part whose rail is shown
  const [partList, setPartList] = useState(null)  // GET /api/parts: which parts are on
  const enabled = enabledParts(partList)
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

  useEffect(() => { api.parts().then(({ parts }) => setPartList(parts)).catch(() => {}) }, [])
  const enabledKey = enabled.join(',')
  useEffect(() => {  // the part you are in was switched off → Home
    if (part && !enabledKey.split(',').includes(part)) { setPart(null); setSelectedId(null) }
  }, [enabledKey, part])

  const selected = jobs.find((j) => j.id === selectedId) || null

  const navigate = (id) => {
    const owner = partFor(id, part, jobs)
    // shared screens (Activity, Brand, Ready, Settings) keep the part; a switched-off part's screen (an Activity
    // item still running there) opens without entering that part
    if (owner !== undefined && enabled.includes(owner)) setPart(owner)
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

  const goHome = () => { navigate(null); setPart(null) }
  const partHome = (next) => { navigate(null); setPart(next) }
  const inPartScreen = part && PART_SCREENS[part].some((screen) => screen.id === selectedId)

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
            <p>Clips, stories, voices and posts. 100% local.</p>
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
          <button className={`voicebtn ${part === null && selectedId === null ? 'on' : ''}`} onClick={goHome}>Home</button>
          <button className={`voicebtn ${selectedId === ACTIVITY ? 'on' : ''}`} onClick={() => navigate(ACTIVITY)}>
            Activity{busyCount ? <span className="badge">{busyCount}</span> : ''}
            {needCount ? <span className="badge attention" title="Needs you">{needCount}</span> : ''}</button>
          {part ? <nav className="rail-part" aria-label={PART_INFO[part].label}>
            <button className={`voicebtn rail-part-home ${selectedId === null ? 'on' : ''}`} onClick={() => partHome(part)}>
              {PART_INFO[part].icon} {PART_INFO[part].label}</button>
            {PART_SCREENS[part].map((screen) => <button key={screen.id}
              className={`voicebtn rail-sub ${selectedId === screen.id ? 'on' : ''}`} onClick={() => navigate(screen.id)}>
              {screen.label}</button>)}
            {part === 'clips' && <JobList jobs={jobs} selectedId={selectedId} onSelect={navigate} onDelete={onDelete} />}
          </nav> : enabled.map((p) => <button key={p} className="voicebtn" onClick={() => partHome(p)}>
            {PART_INFO[p].icon} {PART_INFO[p].label}</button>)}
          <div className="rail-shared">
            <button className={`voicebtn ${[VOICE, KIT, AUDIENCE].includes(selectedId) ? 'on' : ''}`} onClick={() => navigate(KIT)}>Brand</button>
            <button className={`voicebtn ${selectedId === READY ? 'on' : ''}`} onClick={() => navigate(READY)}>Ready to run?</button>
            <button className={`voicebtn ${selectedId === SETTINGS ? 'on' : ''}`} onClick={() => navigate(SETTINGS)}>Settings</button>
          </div>
        </aside>
        <section className="detail">
          {railCollapsed && <button className="btn ghost rail-toggle" onClick={() => setRailCollapsed(false)}>Show project rail</button>}
          {[VOICE, KIT, AUDIENCE].includes(selectedId) && <nav className="row-btns brand-nav" aria-label="Brand settings">
            <button className="btn ghost" aria-pressed={selectedId === KIT} onClick={() => navigate(KIT)}>Visual identity</button>
            <button className="btn ghost" aria-pressed={selectedId === VOICE} onClick={() => navigate(VOICE)}>Writing style</button>
            <button className="btn ghost" aria-pressed={selectedId === AUDIENCE} onClick={() => navigate(AUDIENCE)}>Audiences</button>
          </nav>}
          {inPartScreen && <button className="btn sm ghost create-back" onClick={() => partHome(part)}>
            ← {PART_INFO[part].label}</button>}
          {selectedId === IDEA ? (
            <IdeaStart onStart={(start) => {
              navigate({ story: STORY, explainer: EXPLAINER, studio: SCRIPT_SHORT }[start.format])
              setSeed({ ...start, at: Date.now() })
            }} />
          ) : selectedId === ACTIVITY ? (
            <Activity data={activity} onOpen={openActivity} onDismissed={reloadActivity} onChanged={reloadActivity} />
          ) : selectedId === READY ? (
            <Ready />
          ) : selectedId === SETTINGS ? (
            <PartsSettings parts={partList} onChanged={setPartList} />
          ) : selectedId === STORY ? (
            <StoryStudio openId={openStoryId} seed={seed?.format === 'story' ? seed : null} />
          ) : selectedId === CHARACTERS ? (
            <CharacterStudio />
          ) : selectedId === SHOWCASE ? (
            <Showcase />
          ) : selectedId === RELEASE_WATCH ? (
            <ReleaseWatch />
          ) : selectedId === TEEN_TAAL ? (
            <TeenTaal />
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
          ) : part ? <PartHome part={part} jobs={jobs} onChoose={navigate} onDelete={onDelete}
            onDraft={(id) => { navigate(SCRIPT_SHORT); setOpenDraftId(id) }}
            onStory={(id) => { navigate(STORY); setOpenStoryId(id) }} />
            : <Home enabled={enabled} jobs={jobs} activity={activity} onPart={partHome} onChoose={navigate}
              onDraft={(id) => { navigate(SCRIPT_SHORT); setOpenDraftId(id) }}
              onStory={(id) => { navigate(STORY); setOpenStoryId(id) }} />}
        </section>
      </main>
    </div>
  )
}
