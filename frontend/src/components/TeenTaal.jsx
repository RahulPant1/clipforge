import './TeenTaal.css'
import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Teen Taal: episodes → stories, letters, anecdotes and Medium drafts (docs/teen-taal.md). Local stages (download,
// transcription, slices…) run here in the background queue; the reading and writing stages run in Claude Code or
// Codex: copy the prompt, paste it there. The tracker reads the files, so work done in either place shows up here.
const STATE = { done: '✓ Done', skipped: '– Not needed', next: '→ Next', todo: 'To do' }

function seconds(stamp) {
  return String(stamp).split(':').reduce((t, x) => t * 60 + Number(x), 0)
}

function copy(text, setNote) {
  navigator.clipboard.writeText(text).then(() => setNote('Copied'), () => setNote('Copy failed: select and copy by hand'))
}

function Stages({ ep, onRun, busy }) {
  const [prompt, setPrompt] = useState(null)
  const [note, setNote] = useState('')
  const show = (stage) => {
    if (ep.show === 'teen-taal') {
      api.teenTaalPrompt(ep.id, stage).then(setPrompt, (e) => setNote(e.message))
      return
    }
    setPrompt({ text: `Resume the ${stage} stage for ${ep.show}/${ep.id} under backend/data/experiments.
Follow docs/teen-taal.md and the Podcast Stories section of docs/guide.md. Use the episode metadata for languages.
Only the extractor reads the full transcript. Use item packets and timestamped slices in later stages.
Record the stage, agent and model (if known), and next action in claude/progress.md.` })
  }
  const running = ep.run && ['queued', 'running'].includes(ep.run.state)
  return <div className="card">
    <table className="showcase-table"><tbody>
      {ep.stages.map((s) => <tr key={s.id}>
        <td className="small"><strong>{s.label}</strong>
          <div className="muted">{s.kind === 'agent' ? 'Claude Code or Codex' : s.gpu ? 'Here · GPU' : 'Here'}</div></td>
        <td className="small">{STATE[s.state]}</td>
        <td className="row-btns">
          {s.kind === 'local'
            ? <button className="btn sm ghost" disabled={busy || running} onClick={() => onRun(s.id)}>
              {s.state === 'done' ? 'Run again' : 'Run'}</button>
            : <button className="btn sm ghost" onClick={() => show(s.id)}>Copy prompt</button>}
        </td>
      </tr>)}
    </tbody></table>
    {ep.run && <div className="small">
      <strong>Last run here:</strong> {ep.run.stage} · {ep.run.state === 'interrupted' ? 'Interrupted' : ep.run.state}{ep.run.error && <span className="warning"> — {ep.run.error}</span>}
      {ep.run.log?.length > 0 && <pre className="tt-log">{ep.run.log.slice(-12).join('\n')}</pre>}
    </div>}
    {prompt && <div className="form">
      <p className="small">Paste into Claude Code or Codex. The agent records its
        progress in claude/progress.md, so another agent can pick up where it stopped.</p>
      <textarea readOnly rows={10} value={prompt.text} />
      <div className="row-btns">
        <button className="btn" onClick={() => copy(prompt.text, setNote)}>Copy</button>
        <button className="btn ghost" onClick={() => setPrompt(null)}>Close</button>
        <span className="small muted">{note}</span>
      </div>
    </div>}
    {ep.progress.length > 0 && <details><summary className="small">Handoff log (progress.md)</summary>
      <pre className="tt-log">{ep.progress.join('\n')}</pre></details>}
  </div>
}

const REVIEW_LABELS = {
  extracted: 'Extracted', draft: 'Draft', reviewed: 'Reviewed',
  review_recorded: 'Review recorded', changes_since_review: 'Changes since review',
}

// Editorial files use headings and links. Render them as React text and allow only web links.
function EditorialText({ text }) {
  return text.split('\n').map((line, index) => {
    const heading = /^(#{1,6})\s+(.+)$/.exec(line)
    if (heading) {
      const Tag = `h${Math.min(6, heading[1].length + 2)}`
      return <Tag key={index}>{heading[2]}</Tag>
    }
    const parts = line.split(/(\[[^\]]+\]\(https?:\/\/[^)\s]+\))/i)
    return <div key={index}>{parts.map((part, i) => {
      const link = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/i.exec(part)
      return link ? <a key={i} href={link[2]} target="_blank" rel="noreferrer">{link[1]}</a> : part
    })}{!line && <br />}</div>
  })
}

function EditorialFile({ ep, path, label, onCopy }) {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState(null)
  useEffect(() => {
    let live = true
    api.podcastFile(ep.show, ep.id, path).then(
      (text) => { if (live) setResult({ text }) },
      (error) => { if (live) setResult({ error: error.message }) },
    )
    return () => { live = false }
  }, [ep.show, ep.id, path, attempt])
  return <div className="tt-text">
    <div className="tt-text-head"><strong>{label}</strong>
      <button className="btn sm ghost" disabled={!result?.text} onClick={() => onCopy(result.text)}>Copy text</button>
    </div>
    {result?.error ? <div role="alert" className="banner error">
      <p>Could not load {label}. {result.error}</p>
      <button className="btn sm ghost" onClick={() => { setResult(null); setAttempt(attempt + 1) }}>Retry</button>
    </div> : <div className="tt-body">
      {result ? <EditorialText text={result.text} /> : <span role="status">Loading {label}…</span>}
    </div>}
  </div>
}

function Reader({ ep, files, title }) {
  const pick = (name) => files.find((f) => f.endsWith('/' + name))
  const [note, setNote] = useState('')
  const [language, setLanguage] = useState('both')
  const [compare, setCompare] = useState(false)
  const block = (path, label) => path && <EditorialFile key={path} ep={ep} path={path} label={label}
    onCopy={(text) => copy(text, setNote)} />
  const pair = (hi, en, hiLabel, enLabel) => {
    const h = pick(hi), e = pick(en)
    if (!h || !e) return block(h, hiLabel) || block(e, enLabel)
    return <div className={language === 'both' ? 'tt-pair' : ''}>
      {language !== 'en' && block(h, hiLabel)}
      {language !== 'hi' && block(e, enLabel)}
    </div>
  }
  // A rewrite under the story rules (story.en.v2.md) is shown first; the reviewed draft stays one click away
  const rewrite = pick('story.en.v2.md')
  const [original, setOriginal] = useState(false)
  const englishStory = rewrite && !original ? 'story.en.v2.md' : 'story.en.md'
  const story = pair('story.hi.md', englishStory, 'हिंदी', rewrite && !original ? 'English (rewrite)' : 'English')
  const source = pair('source.hi.md', 'source.en.md', 'हिंदी स्रोत', 'English source')
  const bilingual = ['story', 'source'].some((name) => pick(`${name}.hi.md`) && pick(`${name}.en.md`))
  const archive = pick('archive.md')
  const notes = { 'additions.md': 'What the story adds', 'review.md': 'Review', 'notes.md': 'Notes',
    'sources.md': 'Where each part comes from', 'additions.v2.md': 'What the rewrite adds',
    'v2-notes.md': 'Rewrite notes' }
  const availableNotes = Object.entries(notes).filter(([name]) => pick(name))
  if (!story && !source && !archive && !availableNotes.length) return <p className="muted">Nothing written for {title} yet.</p>
  return <div>
    {bilingual && <div className="tt-tabs" role="group" aria-label="Reading language">
      {[['both', 'Both'], ['hi', 'हिंदी'], ['en', 'English']].map(([id, label]) =>
        <button key={id} className={language === id ? 'on' : ''} aria-pressed={language === id}
          onClick={() => setLanguage(id)}>{label}</button>)}
    </div>}
    {rewrite && <button className="btn ghost sm" aria-pressed={original} onClick={() => setOriginal(!original)}
      title="The rewrite follows the story rules; the original is the reviewed draft the Hindi matches">
      {original ? 'Show the rewrite' : 'Show the original English'}</button>}
    {story && source && <button className="btn ghost sm" aria-pressed={compare}
      onClick={() => setCompare(!compare)}>{compare ? 'Close comparison' : 'Compare draft and source'}</button>}
    {compare && story && source ? <div className="tt-pair">{story}{source}</div> : <>
    {story || (!source && block(archive, 'Source archive'))}
    {story ? source && <details className="tt-fold"><summary>What was said on the show</summary>{source}</details> : source}
    </>}
    {availableNotes.length > 0 && <details className="tt-fold"><summary>Editor’s notes and review</summary>
      {availableNotes.map(([name, label]) => block(pick(name), label))}</details>}
    {(story || source) && <VoicePrompt ep={ep} files={files} title={title} onNote={setNote} />}
    <span className="small muted" role="status">{note}</span>
  </div>
}

// Copies a Social → Medium drafts prompt for a piece in the user's own voice (docs/medium/voice.md) from this item
function VoicePrompt({ ep, files, title, onNote }) {
  const folder = files[0]?.split('/').slice(0, -1).join('/')
  const where = `backend/data/experiments/${ep.show}/${ep.id}/claude/${folder}`
  const idea = `${ep.show_title}${ep.number ? ` episode ${ep.number}` : ''} (${ep.id}), ${title}: "${ep.title}". `
    + `Read the files in ${where} (source.en.md, and story.en.v2.md or story.en.md if there) and episode.info.json `
    + 'for the credit link (webpage_url, with the time of the first span).'
  const ask = (form) => api.mediumDraftPrompt(idea, form).then((r) => copy(r.text, onNote), (e) => onNote(e.message))
  return <div className="row-btns" aria-label="Write in my voice">
    <span className="small muted">In my voice (Medium drafts):</span>
    <button className="btn sm ghost" onClick={() => ask('poem')}>Copy poem prompt</button>
    <button className="btn sm ghost" onClick={() => ask('story')}>Copy story prompt</button>
  </div>
}

const BADGE = {
  story: ['Story', 'good', 'Has an editorial draft'],
  collection: ['In collection', 'info', ''],
  possible: ['Story possible', 'warn', 'Worth a story: not written yet (only 3-5 are written per episode)'],
  thin: ['Too short', 'muted', 'Too short or slight for a story of its own; its faithful text is kept'],
}

function Badge({ status }) {
  const [label, tone, tip] = BADGE[status?.kind] || BADGE.thin
  return <span className={`tt-badge ${tone}`} title={tip || `Part of ${status.host}'s collection`}>
    {status?.kind === 'collection' ? `In ${status.host}'s collection` : label}</span>
}

// The prompt to paste into Claude Code / Codex that writes stories for the chosen items (Opus, then Sonnet review)
function WritePrompt({ ep, ids, label }) {
  const [p, setP] = useState(null)
  const [note, setNote] = useState('')
  if (!ids.length) return null
  return <div className="tt-fold">
    <button className="btn sm ghost" onClick={() => api.teenTaalPrompt(ep.id, 'write', ids).then(setP,
      (e) => setNote(e.message))}>{label}</button>
    {p && <div className="form">
      <p className="small">Paste into Claude Code or Codex (model: <strong>{p.model}</strong>). Then run the review
        prompt (Sonnet) from ⚙ Workflow.</p>
      <textarea readOnly rows={8} value={p.text} />
      <div className="row-btns"><button className="btn" onClick={() => copy(p.text, setNote)}>Copy</button>
        <button className="btn ghost" onClick={() => setP(null)}>Close</button></div>
    </div>}
    <span className="small muted">{note}</span>
  </div>
}

function Outcomes({ ep, item }) {
  const keys = ['views', 'saves', 'shares']
  const [values, setValues] = useState(item.outcomes || {})
  const [status, setStatus] = useState('')
  function save(event) {
    event.preventDefault()
    const body = Object.fromEntries(keys.map((key) => [key, values[key] == null || values[key] === ''
      ? null : Number(values[key])]))
    setStatus('Saving…')
    api.podcastOutcomes(ep.show, ep.id, item.id, body).then(() => setStatus('Saved'), (e) => setStatus(e.message))
  }
  return <details className="tt-fold"><summary>Post results
    {keys.some((key) => item.outcomes?.[key] != null) && ' · Recorded'}</summary>
    <form className="row-btns" onSubmit={save}>
      {keys.map((key) => <label key={key}>{key}<input type="number" min="0" step="1" value={values[key] ?? ''}
        onChange={(e) => setValues({ ...values, [key]: e.target.value })} /></label>)}
      <button className="btn ghost sm">Save results</button><span role="status">{status}</span>
    </form>
  </details>
}

function Item({ ep, item, initiallyOpen }) {
  const [open, setOpen] = useState(initiallyOpen)
  const spans = item.spans || []
  const [start, end] = (spans[0] || []).map(seconds)
  const heard = ep.listening[item.id]
  return <div className={`tt-item ${open ? 'open' : ''}`}>
    <button className="tt-item-head tt-item-with-icon" aria-expanded={!!open} onClick={() => setOpen(!open)}>
      <span className="tt-stars">{'★'.repeat(item.worth || 0)}</span>
      <span className="tt-title">{item.title_en || item.title_hi}{item.title_en && item.title_hi && <span className="tt-hi">{item.title_hi}</span>}</span>
      <span className="tt-meta">{item.type === 'comment' ? 'comment · ' : ''}{item.writer || item.teller} · {spans[0]?.[0]}
        <Badge status={item.status} />{item.review !== 'extracted' && item.review && <span> · {REVIEW_LABELS[item.review]}</span>}</span>
    </button>
    {open && <div className="tt-item-body">
      {item.gist_en && <p className="muted">{item.gist_en}</p>}
      {ep.show === 'teen-taal' && item.status.kind === 'possible' && <WritePrompt ep={ep} ids={[item.id]} label="Copy prompt to write this story" />}
      {item.status.kind === 'story' && <ul className="small">
        <li>Source {item.files.some((file) => /\/source\.(hi|en)\.md$/.test(file)) ? 'available' : 'missing'}</li>
        <li>Transcript {item.missing || (typeof item.completeness === 'number' && item.completeness < 4) ? 'has flagged gaps' : 'see the source and audio'}</li>
        {typeof item.missing === 'string' && item.missing && <li>{item.missing}</li>}
        <li>Draft languages {(ep.draft_languages || []).map((lang) =>
          `${lang.toUpperCase()} ${item.files.some((file) => file.endsWith(`/story.${lang}.md`)) ? 'available' : 'missing'}`).join(' · ')}</li>
        <li>Editorial review: {REVIEW_LABELS[item.review] || 'pending'}. See editor’s notes for accuracy and readability findings.</li>
      </ul>}
      <Reader ep={ep} files={item.files} title={item.id} />
      {item.status.kind === 'story' && <Outcomes ep={ep} item={item} />}
      {ep.has_audio && end > start && <details className="tt-fold"><summary>Listen to this part of the episode</summary>
        <div className="row-btns">
          <audio controls preload="none" src={api.podcastAudio(ep.show, ep.id, start, Math.min(end, start + 300))} />
          <label className="small"><input type="checkbox" defaultChecked={heard?.done}
            onChange={(e) => api.podcastListen(ep.show, ep.id, item.id, e.target.checked, heard?.note || '')} /> Checked by
            ear</label>
        </div></details>}
    </div>}
  </div>
}

// Reader names: tales (kissa, legend, joke) · the hosts' own lives · their ideas · listeners' letters (comments read
// on air are short letters, so they live here too) · each host's collection
const SECTIONS = [['story', 'Tales · क़िस्से', ['story']], ['anecdote', "From the hosts' lives · आपबीती", ['anecdote']],
  ['thought', "Hosts' ideas · विचार", ['thought']], ['letter', 'Letters · चिट्ठियाँ', ['letter', 'comment']],
  ['hosts', 'Host collections', []]]
const TYPES_OF = Object.fromEntries(SECTIONS.map(([k, , types]) => [k, types]))

function Workflow({ ep, onRun, busy }) {
  const notes = Object.entries(ep.texts).filter(([, t]) => t)
  return <div>
    <p className="muted">For making episodes. Local steps run here; the reading and writing steps run in Claude
      Code or Codex from the copied prompt.</p>
    <Stages ep={ep} onRun={onRun} busy={busy} />
    {notes.map(([name, t]) => <details key={name} className="tt-fold"><summary>{name}</summary>
      <div className="tt-body">{t}</div></details>)}
  </div>
}

function Episode({ id, show, itemId, onBack }) {
  const [ep, setEp] = useState(null)
  const [section, setSection] = useState(null)
  const [workflow, setWorkflow] = useState(false)
  const [onlyStories, setOnlyStories] = useState(false)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const load = () => api.podcastEpisode(show, id).then(setEp, (e) => setErr(e.message))
  useEffect(() => { load() }, [id])
  useEffect(() => {
    if (!ep?.run || !['queued', 'running'].includes(ep.run.state)) return
    const t = setTimeout(load, 3000)
    return () => clearTimeout(t)
  }, [ep])
  const run = (stage) => {
    setBusy(true)
    api.podcastRun(show, id, stage).then(load, (e) => setErr(e.message)).finally(() => setBusy(false))
  }
  if (!ep) return <div className="tt">{err ? <div className="banner error">{err}</div> : 'Loading…'}</div>
  const count = (s) => s === 'hosts' ? ep.collections.length : ep.items.filter((i) => TYPES_OF[s].includes(i.type)).length
  const selectedItem = ep.items.find((i) => i.id === itemId)
  const active = section || SECTIONS.find(([key, , types]) => selectedItem ? types.includes(selectedItem.type) : count(key))?.[0]
  const inSection = ep.items.filter((i) => TYPES_OF[active]?.includes(i.type))
  const teen = show === 'teen-taal'
  const possible = inSection.filter((i) => i.status.kind === 'possible').map((i) => i.id)
  const items = inSection.filter((i) => !onlyStories || i.status.kind === 'story')
    .sort((a, b) => (b.worth || 0) - (a.worth || 0))
  return <div className="tt">
    <button className="btn ghost sm" onClick={onBack}>← Podcast Stories</button>
    <div className="tt-ep-head">
      <h2>{ep.show_title}{ep.number ? ` · Episode ${ep.number}` : ''}</h2>
      <button className={`btn sm ${workflow ? '' : 'ghost'}`} onClick={() => setWorkflow(!workflow)}>
        {workflow ? 'Back to reading' : 'Workflow'}</button>
    </div>
    <div className="row-btns">
      <strong>{ep.run && ['queued', 'running'].includes(ep.run.state) ? `Preparing work · ${ep.run.stage}`
        : ep.stages.find((stage) => stage.state === 'next')?.label || 'All applicable stages recorded'}</strong>
      <span className="muted">{ep.stages.filter((stage) => stage.state === 'done').length} completed ·
        {' '}{ep.items.filter((item) => ['changes_since_review', 'draft'].includes(item.review)).length} drafts needing review</span>
      <button className="btn ghost sm" onClick={load}>Refresh progress</button>
    </div>
    <p className="muted">{ep.title} · <a href={ep.url} target="_blank" rel="noreferrer">Original episode</a></p>
    {err && <div className="banner error">{err}</div>}
    {workflow ? <Workflow ep={ep} onRun={run} busy={busy} /> : <>
      <div className="tt-tabs">
        {SECTIONS.filter(([t]) => count(t)).map(([t, label]) =>
          <button key={t} className={active === t ? 'on' : ''} onClick={() => setSection(t)}>
            {teen ? label : ({ story: 'Stories', anecdote: 'Anecdotes', thought: 'Ideas', letter: 'Listener contributions', hosts: 'Collections' }[t])} <span>{count(t)}</span></button>)}
      </div>
      {active === 'hosts' ? <>
        <p className="muted">Each host's short anecdotes, gathered into one piece.</p>
        {ep.collections.map((c) => <div key={c.kind + c.host} className="tt-item open">
          <div className="tt-item-head"><span className="tt-title">{c.host}
            <span className="tt-hi">{c.kind === 'anecdotes' ? 'short anecdotes' : 'thoughts'}</span></span></div>
          <div className="tt-item-body"><Reader ep={ep} files={c.files} title={c.host} /></div>
        </div>)}
      </> : <>
        <label className="small"><input type="checkbox" checked={onlyStories}
          onChange={(e) => setOnlyStories(e.target.checked)} /> Drafts only</label>
        {teen && <WritePrompt ep={ep} ids={possible} label={`Copy prompt to write all ${possible.length} possible stories here`} />}
        {items.map((i) => <Item key={i.id} ep={ep} item={i} initiallyOpen={i.id === itemId} />)}
      </>}
    </>}
  </div>
}

// a drawn character for each host: original stand-ins designed from a description in Characters (never photos)
function HostCast() {
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { api.teenTaalHosts().then(setData, (e) => setErr(e.message)) }, [])
  if (!data || !data.hosts.length) return null
  const pick = (host, id) => api.teenTaalSetHosts({ ...data.cast, [host]: id })
    .then((r) => setData({ ...data, cast: r.cast }), (e) => setErr(e.message))
  return <details className="tt-fold"><summary>Host characters · {Object.keys(data.cast).length}/{data.hosts.length}</summary>
    <div className="form">
      <p className="small muted">A drawn character for each host, for posters and story pictures. Use original
        stand-ins made from a description in Create → Characters, not likenesses of the real hosts.</p>
      {err && <div className="banner error">{err}</div>}
      {data.hosts.map((host) => <label key={host}>{host} <select value={data.cast[host] || ''}
        onChange={(e) => pick(host, e.target.value)}>
        <option value="">no character yet</option>
        {data.characters.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>)}
    </div></details>
}

function ImportPodcast({ episodes, onAdded }) {
  const [form, setForm] = useState({ show: '', name: '', title: '', url: '', language: 'en', drafts: 'en',
    audio_url: '', feed: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [feedUrl, setFeedUrl] = useState('')
  const [feed, setFeed] = useState(null)
  const [loading, setLoading] = useState(false)
  function loadFeed() {
    setLoading(true)
    setError('')
    api.podcastFeed(feedUrl.trim()).then((data) => {
      setFeed(data)
      const slug = data.title.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
      setForm((current) => ({ ...current, name: current.name || data.title, show: current.show || slug,
        language: data.language || current.language }))
    }, (e) => setError(e.message)).finally(() => setLoading(false))
  }
  function pickEpisode(id) {
    const row = feed.episodes.find((episode) => episode.id === id)
    if (!row) return setForm((current) => ({ ...current, audio_url: '', feed: '' }))
    setForm((current) => ({ ...current, title: row.title, url: row.page || feed.feed, audio_url: row.audio,
      feed: feed.feed }))
  }
  const minutes = (s) => (s ? ` · ${Math.round(s / 60)} min` : '')
  const shows = [...new Map(episodes.filter((row) => row.show !== 'teen-taal')
    .map((row) => [row.show, row])).values()]
  const set = (key, value) => setForm((current) => ({ ...current, [key]: value }))
  function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    api.podcastImport({ ...form, drafts: form.drafts.split(',') })
      .then(onAdded, (e) => setError(e.message)).finally(() => setBusy(false))
  }
  return <form className="form" onSubmit={submit}>
    <label>Reuse show settings<select value={shows.some((row) => row.show === form.show) ? form.show : ''}
      onChange={(e) => {
        const row = shows.find((episode) => episode.show === e.target.value)
        setForm({ ...form, show: row?.show || '', name: row?.show_title || '',
          language: row?.language || 'en', drafts: row?.draft_languages?.join(',') || 'en' })
      }}>
      <option value="">New show</option>
      {shows.map((row) => <option key={row.show} value={row.show}>{row.show_title}</option>)}
    </select></label>
    <label>RSS feed (optional: a show's open podcast feed instead of YouTube)
      <span style={{ display: 'flex', gap: 8 }}><input style={{ flex: 1 }} value={feedUrl} placeholder="https://…/feed" onChange={(e) => setFeedUrl(e.target.value)} />
        <button type="button" className="btn ghost" disabled={loading || !feedUrl.trim()} onClick={loadFeed}>
          {loading ? 'Reading…' : 'Load episodes'}</button></span></label>
    {feed && <label>Episode from {feed.title} ({feed.total} with audio{feed.total > feed.episodes.length
      ? `, newest ${feed.episodes.length} shown` : ''})
      <select value={form.audio_url ? feed.episodes.find((row) => row.audio === form.audio_url)?.id || '' : ''}
        onChange={(e) => pickEpisode(e.target.value)}>
        <option value="">Pick an episode</option>
        {feed.episodes.map((row) => <option key={row.id} value={row.id}>
          {row.imported ? '✓ ' : ''}{row.published} · {row.title}{minutes(row.duration)}</option>)}
      </select></label>}
    {[['name', 'Show name'], ['show', 'Show slug (e.g. cyrus-says)'], ['title', 'Episode title'],
      ['url', form.audio_url ? 'Episode page (credited in the stories)' : 'Official YouTube episode link']].map(([key, label]) =>
      <label key={key}>{label}<input required value={form[key]} onChange={(e) => set(key, e.target.value)} /></label>)}
    <label>Spoken language<select value={form.language} onChange={(e) => set('language', e.target.value)}>
      <option value="en">English</option><option value="hi">Hindi</option>
    </select></label>
    <label>Draft languages<select value={form.drafts} onChange={(e) => set('drafts', e.target.value)}>
      <option value="en">English</option><option value="hi">Hindi</option><option value="hi,en">Hindi and English</option>
    </select></label>
    <div><button className="btn" disabled={busy}>{busy ? 'Adding…' : 'Add and transcribe'}</button></div>
    {error && <div className="banner error">{error}</div>}
  </form>
}

export default function PodcastStories({ openId = null, openShow = 'teen-taal' }) {
  const [episodes, setEpisodes] = useState(null)
  const [open, setOpen] = useState(openId ? { show: openShow, id: openId } : null)
  const [view, setView] = useState('stories')
  const [filters, setFilters] = useState({ q: '', show: '', kind: '', review: '', region: '', offset: 0 })
  const [results, setResults] = useState(null)
  const [err, setErr] = useState('')
  const [url, setUrl] = useState('')
  const [number, setNumber] = useState('')
  const filter = (key, value) => setFilters((current) => ({ ...current, offset: 0, [key]: value }))
  useEffect(() => {
    if (!open) api.podcastEpisodes().then((r) => setEpisodes(r.episodes), (e) => setErr(e.message))
  }, [open])
  useEffect(() => {
    if (open || view !== 'stories') return
    let live = true
    const timer = setTimeout(() => api.podcastStories(filters)
      .then((r) => { if (live) setResults(r) }, (e) => { if (live) setErr(e.message) }), 180)
    return () => { live = false; clearTimeout(timer) }
  }, [filters, open, view])
  function add(e) {
    e.preventDefault()
    api.teenTaalNew(url.trim(), Number(number)).then((r) => {
      setUrl(''); setNumber(''); setOpen({ show: 'teen-taal', id: r.id })
    }, (x) => setErr(x.message))
  }
  if (open) return <Episode key={`${open.show}/${open.id}/${open.itemId || ''}`} {...open} onBack={() => setOpen(null)} />
  const shows = new Map((episodes || []).map((e) => [e.show, e.show_title]))
  const visible = episodes?.filter((e) => !filters.show || e.show === filters.show)
  return <div className="tt">
    <h2>Podcast Stories</h2>
    {err && <div className="banner error">{err}</div>}
    <div className="tt-tabs">
      <button className={view === 'stories' ? 'on' : ''} onClick={() => setView('stories')}>Stories</button>
      <button className={view === 'episodes' ? 'on' : ''} onClick={() => setView('episodes')}>Episodes</button>
    </div>
    <div className="row-btns">
      <select aria-label="Podcast" value={filters.show} onChange={(e) => filter('show', e.target.value)}>
        <option value="">All podcasts</option>
        {[...shows].map(([id, title]) => <option key={id} value={id}>{title}</option>)}
      </select>
      {view === 'stories' && <>
        <input aria-label="Search stories" placeholder="Search stories in Hindi or English" value={filters.q}
          onChange={(e) => filter('q', e.target.value)} />
        <select aria-label="Story type" value={filters.kind} onChange={(e) => filter('kind', e.target.value)}>
          <option value="">All types</option>
          {['story', 'anecdote', 'thought', 'letter', 'comment'].map((type) =>
            <option key={type}>{type}</option>)}
        </select>
        <select aria-label="Review status" value={filters.review} onChange={(e) => filter('review', e.target.value)}>
          <option value="">Any review status</option>
          {Object.entries(REVIEW_LABELS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
        <input aria-label="Region" placeholder="Region" value={filters.region} onChange={(e) => filter('region', e.target.value)} />
      </>}
    </div>
    {view === 'stories' ? <>
      {!results && <p className="muted">Loading stories…</p>}
      {results && !results.total && <p className="muted">No stories match these filters.</p>}
      {results?.results.map((r) => <div className="tt-item" key={`${r.show}/${r.episode}/${r.id}`}>
        <button className="tt-item-head" onClick={() => setOpen({ show: r.show, id: r.episode, itemId: r.id })}>
          <span className="tt-title">{r.title_en || r.title_hi}{r.title_en && r.title_hi && <span className="tt-hi">{r.title_hi}</span>}</span>
          <span className="tt-meta">{[r.show_title, r.type, r.region, r.status?.kind === 'collection' ? `In ${r.status.host}’s collection` : REVIEW_LABELS[r.review]].filter(Boolean).join(' · ')}</span>
        </button>
      </div>)}
      {(results?.total > 50 || filters.offset > 0) && <div className="row-btns">
        <button className="btn ghost sm" disabled={!filters.offset} onClick={() => filter('offset', filters.offset - 50)}>Previous</button>
        <button className="btn ghost sm" disabled={filters.offset + 50 >= (results?.total || 0)}
          onClick={() => filter('offset', filters.offset + 50)}>Next</button>
      </div>}
    </> : <>
      {(!filters.show || filters.show === 'teen-taal') && <>
        <HostCast />
        <details className="tt-fold"><summary>Add a Teen Taal episode</summary>
          <form className="row-btns" onSubmit={add}>
            <input aria-label="YouTube link" placeholder="YouTube link" value={url} onChange={(e) => setUrl(e.target.value)} />
            <input aria-label="Episode number" placeholder="Episode no." type="number" min="1" value={number}
              onChange={(e) => setNumber(e.target.value)} />
            <button className="btn" disabled={!url || !number}>Add and prepare</button>
          </form>
        </details>
      </>}
      <details className="tt-fold"><summary>Add another podcast</summary>
        <ImportPodcast episodes={episodes || []} onAdded={({ show, id }) => setOpen({ show, id })} />
        <button className="btn ghost sm" onClick={() => api.podcastEpisodes().then((r) => setEpisodes(r.episodes),
          (e) => setErr(e.message))}>Reload episodes</button>
      </details>
      {visible?.map((e) => <div className="tt-item" key={`${e.show}/${e.id}`}>
        <button className={`tt-item-head ${e.show === 'teen-taal' ? 'tt-item-with-icon' : ''}`}
          onClick={() => setOpen({ show: e.show, id: e.id })}>
          {e.show === 'teen-taal' && <img className="tt-thumb" alt="" loading="lazy"
            src={`/api/teen-taal/episodes/${encodeURIComponent(e.id)}/thumbnail`}
            onError={(ev) => { ev.target.style.visibility = 'hidden' }} />}
          <span className="tt-title">{e.title}<span className="tt-hi">{e.show_title}{e.number ? ` · E${e.number}` : ''}</span></span>
          <span className="tt-meta">{e.items} items · {e.drafts} drafts{e.running ? ' · Running…' : e.next ? ` · ${e.next}` : ''}</span>
        </button>
      </div>)}
      {visible && !visible.length && <p className="muted">No episodes found.</p>}
    </>}
  </div>
}
