import { Component, lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import Activity, { useActivity, useFinishNotifications } from './components/Activity.jsx'
import Ready from './components/Ready.jsx'
import HealthBadge from './components/HealthBadge.jsx'
import JobList from './components/JobList.jsx'
import { Home, PartHome, PartsSettings } from './components/Home.jsx'
import {
  ACTIVITY, AUDIENCE, CHARACTERS, EXPLAINER, IDEA, KIT, LEARN_VIDEO, partInfo, PART_SCREENS, READY, RELEASE_WATCH,
  REVOICE, SCRIPT_SHORT, SETTINGS, SHOWCASE, SPEECH, STORY, TEEN_TAAL, DAILY_DOSE, MEDIUM_DRAFTS, VIDEO_SHORTS, VOICE, enabledParts, partFor,
} from './parts.js'
import { isBusy } from './util.js'
import Icon from './components/Icon.jsx'

const BrandKit = lazy(() => import('./components/BrandKit.jsx'))
const BrandVoice = lazy(() => import('./components/BrandVoice.jsx'))
const Audiences = lazy(() => import('./components/Audiences.jsx'))
const IdeaStart = lazy(() => import('./components/IdeaStart.jsx'))
const StoryStudio = lazy(() => import('./components/StoryStudio.jsx'))
const CharacterStudio = lazy(() => import('./components/CharacterStudio.jsx'))
const ExplainerStudio = lazy(() => import('./components/ExplainerStudio.jsx'))
const Showcase = lazy(() => import('./components/Showcase.jsx'))
const ReleaseWatch = lazy(() => import('./components/ReleaseWatch.jsx'))
const DailyDose = lazy(() => import('./components/DailyDose.jsx'))
const MediumDrafts = lazy(() => import('./components/MediumDrafts.jsx'))
const TeenTaal = lazy(() => import('./components/TeenTaal.jsx'))
const VoiceLab = lazy(() => import('./components/VoiceLab.jsx'))
const RevoicePanel = lazy(() => import('./components/RevoicePanel.jsx'))
const ScriptShort = lazy(() => import('./components/ScriptShort.jsx'))
const NewJob = lazy(() => import('./components/NewJob.jsx'))
const ExportView = lazy(() => import('./components/ExportView.jsx'))
const Workspace = lazy(() => import('./components/Workspace.jsx'))

class ScreenBoundary extends Component {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (this.state.failed) return <div className="banner error" role="alert">
      This screen could not load. <button className="btn ghost sm" onClick={() => window.location.reload()}>Reload ClipForge</button>
    </div>
    return this.props.children
  }
}

// One Settings screen with tabs (the rail has a single Settings button)
const SETTINGS_TABS = [[SETTINGS, 'Parts'], [KIT, 'Visual identity'], [VOICE, 'Writing style'], [AUDIENCE, 'Audiences'],
  [READY, 'Ready to run?']]

export default function App() {
  const [activity, reloadActivity] = useActivity()
  const busyCount = activity ? activity.items.length : 0
  const [jobs, setJobs] = useState([])
  const [menuOpen, setMenuOpen] = useState(false)
  const [railCollapsed, setRailCollapsed] = useState(false)
  const [part, setPart] = useState(null)  // null = Home (the four tiles); else the part whose rail is shown
  const [partList, setPartList] = useState(null)  // GET /api/parts: which parts are on
  const enabled = enabledParts(partList)
  const info = partInfo(partList)
  const [openDraftId, setOpenDraftId] = useState(null)
  const [openStoryId, setOpenStoryId] = useState(null)
  const [openItem, setOpenItem] = useState(null)  // {screen, id}: the item a Recent / Activity row opens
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
    setOpenItem(null)
    setOpenDraftId(null)
    setOpenStoryId(null)
    setSeed(null)  // a brief from "Start from an idea" applies to the screen it opened, once
    setMenuOpen(false)
  }

  const openActivity = (target) => {
    if (target.screen === 'local' && target.id === 'script/new') { navigate(SCRIPT_SHORT); setOpenItem(target) }
    else if (target.screen === 'job' || target.screen === 'local') navigate(target.id)
    else if (target.screen === 'post') { navigate(target.id); setOpenItem(target) }
    else if (target.screen === 'export') { navigate(SCRIPT_SHORT); setOpenItem(target) }
    else if (target.screen === 'story') { navigate(STORY); setOpenStoryId(target.id) }
    else if (target.screen === 'explainer') { navigate(EXPLAINER); setOpenItem(target) }
    else if (target.screen === 'characters') { navigate(CHARACTERS); setOpenItem(target) }
    else if (target.screen === 'draft') { navigate(SCRIPT_SHORT); setOpenDraftId(target.id) }
    else if (target.screen === 'revoice') { navigate(REVOICE); setOpenItem(target) }
    else if (target.screen === 'release-watch') { navigate(RELEASE_WATCH); setOpenItem(target) }
    else if ([DAILY_DOSE, MEDIUM_DRAFTS].includes(target.screen)) { navigate(target.screen); setOpenItem(target) }
    else if (target.screen === 'teen-taal') { navigate(TEEN_TAAL); setOpenItem(target) }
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
          <span className="logo"><Icon name="scissors" size={24} /></span>
          <div>
            <h1>ClipForge</h1>
            <p>Clips, stories, voices and posts. 100% local.</p>
          </div>
        </div>
        <div className="header-actions">
          <button type="button" className="health-link" title="Ready to run? — check models and tools" onClick={() => navigate(READY)}><HealthBadge /></button>
          <button type="button" className="btn mobile-menu" aria-expanded={menuOpen} aria-controls="workspace-navigation"
            onClick={() => setMenuOpen((open) => !open)}>{menuOpen ? 'Close menu' : 'Menu'}</button>
        </div>
      </header>

      {error && <div className="banner error">{error}</div>}

      <main className={railCollapsed ? "rail-collapsed" : ""}>
        <aside id="workspace-navigation" className={menuOpen ? 'menu-open' : ''}
          onKeyDown={(event) => { if (event.key === 'Escape') setMenuOpen(false) }}>
          <button className="btn sm ghost rail-toggle" title="Hide the menu" aria-label="Hide the menu" onClick={() => setRailCollapsed(true)}>«</button>
          <button className={`voicebtn ${part === null && selectedId === null ? 'on' : ''}`} onClick={goHome}><Icon name="home" /> Home</button>
          <button className={`voicebtn ${selectedId === ACTIVITY ? 'on' : ''}`} onClick={() => navigate(ACTIVITY)}>
            <Icon name="activity" /> Activity{busyCount ? <span className="badge">{busyCount}</span> : ''}</button>
          {part ? <nav className="rail-part" aria-label={info[part].label}>
            <button className={`voicebtn rail-part-home ${selectedId === null ? 'on' : ''}`} onClick={() => partHome(part)}>
              <Icon name={part} /> {info[part].label}</button>
            {PART_SCREENS[part].map((screen) => <button key={screen.id}
              className={`voicebtn rail-sub ${selectedId === screen.id ? 'on' : ''}`} onClick={() => navigate(screen.id)}>
              {screen.label}</button>)}
            {part === 'clips' && <JobList jobs={jobs} selectedId={selectedId} onSelect={navigate} onDelete={onDelete} />}
          </nav> : null}
          <div className="rail-shared">
            <button className={`voicebtn ${SETTINGS_TABS.some(([id]) => id === selectedId) ? 'on' : ''}`}
              onClick={() => navigate(SETTINGS)}><Icon name="settings" /> Settings</button>
          </div>
        </aside>
        <section className="detail">
          {railCollapsed && <button className="btn sm ghost rail-toggle" title="Show the menu" aria-label="Show the menu" onClick={() => setRailCollapsed(false)}>» Menu</button>}
          {SETTINGS_TABS.some(([id]) => id === selectedId) && <nav className="row-btns brand-nav" aria-label="Settings">
            {SETTINGS_TABS.map(([id, label]) => <button key={id} className="btn ghost" aria-pressed={selectedId === id}
              onClick={() => navigate(id)}>{label}</button>)}
          </nav>}
          {inPartScreen && <button className="btn sm ghost create-back" onClick={() => partHome(part)}>
            ← {info[part].label}</button>}
          <ScreenBoundary key={selectedId || part || 'home'}>
            <Suspense fallback={<p role="status">Loading screen…</p>}>
              {selectedId === IDEA ? (
                <IdeaStart onStart={(start) => {
                  navigate({ story: STORY, explainer: EXPLAINER, studio: SCRIPT_SHORT }[start.format])
                  setSeed({ ...start, at: Date.now() })
                }} />
              ) : selectedId === ACTIVITY ? (
                <Activity data={activity} enabled={enabled} jobs={jobs} onOpen={openActivity} onDismissed={reloadActivity} onChanged={reloadActivity} />
              ) : selectedId === READY ? (
                <Ready />
              ) : selectedId === SETTINGS ? (
                <PartsSettings parts={partList} onChanged={setPartList} />
              ) : selectedId === STORY ? (
                <StoryStudio openId={openStoryId} seed={seed?.format === 'story' ? seed : null} />
              ) : selectedId === CHARACTERS ? (
                <CharacterStudio key={openItem?.id || 'c'} openId={openItem?.screen === 'characters' ? openItem.id : null} />
              ) : selectedId === SHOWCASE ? (
                <Showcase />
              ) : selectedId === RELEASE_WATCH ? (
                <ReleaseWatch key={openItem?.id || 'r'} openId={openItem?.screen === 'release-watch' ? openItem.id : null} />
              ) : selectedId === DAILY_DOSE ? (
                <DailyDose openId={openItem?.id} />
              ) : selectedId === MEDIUM_DRAFTS ? (
                <MediumDrafts openId={openItem?.id} />
              ) : selectedId === TEEN_TAAL ? (
                <TeenTaal key={JSON.stringify([openItem?.show, openItem?.id])} openShow={openItem?.show} openId={openItem?.screen === 'teen-taal' ? openItem.id : null} />
              ) : selectedId === EXPLAINER ? (
                <ExplainerStudio openId={openItem?.screen === 'explainer' ? openItem.id : null} seed={seed?.format === 'explainer' ? seed : null} />
              ) : selectedId === VOICE ? (
                <BrandVoice />
              ) : selectedId === AUDIENCE ? (
                <Audiences />
              ) : selectedId === SPEECH ? (
                <VoiceLab onRevoice={() => navigate(REVOICE)} />
              ) : selectedId === KIT ? (
                <BrandKit />
              ) : selectedId === SCRIPT_SHORT && openItem?.screen === 'export' ? (
                <ExportView item={openItem} onOpen={openActivity} />
              ) : selectedId === SCRIPT_SHORT ? (
                <ScriptShort localDraft={openItem?.screen === 'local'} openDraftId={openDraftId} seed={seed?.format === 'studio' ? seed : null} />
              ) : selectedId === REVOICE ? (
                <div className="revoice-workspace"><RevoicePanel key={openItem?.id || 'v'} openId={openItem?.screen === 'revoice' ? openItem.id : null} onVoiceLibrary={() => navigate(SPEECH)} /></div>
              ) : selected ? (
                <Workspace initialPost={openItem?.screen === 'post' ? openItem : null} key={selected.id} job={selected} onChanged={changed} />
              ) : selectedId === VIDEO_SHORTS || selectedId === LEARN_VIDEO ? (
                <NewJob key={selectedId} purpose={selectedId === LEARN_VIDEO ? 'learn' : 'create'}
                  onCreated={(job) => {
                    setSelectedId(job.id)
                    changed()
                  }}
                  onOpen={navigate}
                />
              ) : part ? <PartHome part={part} info={info[part]} jobs={jobs} onChoose={navigate} onDelete={onDelete} onOpen={openActivity}
                onDraft={(id) => { navigate(SCRIPT_SHORT); setOpenDraftId(id) }}
                onStory={(id) => { navigate(STORY); setOpenStoryId(id) }} />
                : <Home info={info} onChoose={navigate} enabled={enabled} jobs={jobs} activity={activity} onPart={partHome} onOpen={openActivity} />}
            </Suspense>
          </ScreenBoundary>
        </section>
      </main>
    </div>
  )
}
