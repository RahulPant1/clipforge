import OutputControls, { editSection } from './OutputControls.jsx'
import { useRecovery } from './Recovery.jsx'
import './DailyDose.css'
import PosterDesign from './PosterDesign.jsx'
import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Daily Dose: light India news and fun facts as a daily Instagram carousel, told by your desi cast. Research is done
// OUTSIDE the app by Claude Code (/daily-dose) or Codex (docs/daily-dose-research.md): each post has its own heading
// and one of eight formats (one a 1-3 page comic strip); every fact is a quote from an approved source; you approve, then draw and post.
const STATUS = { queued: 'Option · waiting for your OK', approved: 'Confirmed · ready to generate',
  rendered: 'Generated · ready to post', published: 'Posted', skipped: 'Skipped' }
const REACTION = { excited: 'excited', happy: 'happy', shocked: 'shocked', sly: 'sly', suspicious: 'suspicious',
  unimpressed: 'unimpressed', confused: 'confused', sleepy: 'sleepy' }

function Problems({ problems }) {
  if (!problems.length) return null
  return <ul className="small rw-problems">
    {problems.map((p, k) => <li key={k} className={p.level}><strong>{p.field || 'item'}</strong>: {p.message}</li>)}
  </ul>
}

function Review({ id }) {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let active = true
    setError('')
    setRows(null)
    api.dailyDoseReview(id).then(r => { if (active) setRows(r.rows) })
      .catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [id, attempt])
  if (error) return <p role="alert" className="small error">Could not load evidence. {error}{' '}
    <button className="btn ghost sm" onClick={() => setAttempt(n => n + 1)}>Retry evidence</button></p>
  if (!rows) return <p className="muted small">Loading the facts…</p>
  return <details><summary>Facts beside their quotes · {rows.filter((r) => r.evidence).length}</summary>
    <table className="showcase-table small"><tbody>
      {rows.filter((r) => r.evidence).map((r, k) => <tr key={k}><td><strong>{r.field}</strong><div>{r.shown}</div></td>
        <td>"{r.evidence}" {r.url && <a href={r.url} target="_blank" rel="noreferrer">{r.source || 'page'}</a>}</td></tr>)}
    </tbody></table></details>
}

const VERDICT = { ready_to_review: 'Ready for your review', revise: 'Revise the draft',
  pick_another_story: 'Pick another story' }
const FINDINGS = [['fun_fact', 'Fun fact'], ['instagram_hook', 'Instagram hook'], ['payoff', 'Payoff'],
  ['cast', 'Cast'], ['revision', 'Suggested edit']]

function Findings({ found, title }) {
  return <div className="card" role="status">
    <div className="small muted">{title}</div>
    <strong>{VERDICT[found.verdict] || found.verdict}</strong>
    {FINDINGS.map(([key, label]) => found[key] && <p key={key} className="small"><strong>{label}</strong> · {found[key]}</p>)}
  </div>
}

// The writer's own appeal review (Claude Code / Codex, saved in the item), the local model's second opinion, and the
// prompt to paste into Claude Code / Codex that revises the story with those findings.
function EditorialReview({ id, item, disabled }) {
  const [second, setSecond] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const saved = item.editorial && VERDICT[item.editorial.verdict] ? item.editorial : null
  async function run() {
    setBusy(true); setError(''); setSecond(null)
    try { setSecond(await api.dailyDoseEditorialReview(id)) }
    catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }
  async function copyRefine() {
    setError('')
    try {
      const { text } = await api.dailyDoseRefinePrompt(id, second || saved)
      await navigator.clipboard.writeText(text)
      setNote('Copied: paste it into Claude Code or Codex, then Reload here')
    } catch (e) { setError(e.message) }
  }
  return <div>
    {saved ? <Findings found={saved} title={`Instagram appeal · by ${saved.by || 'the writer'}`} />
      : <p className="small muted">Instagram appeal: the writer has not saved a review for this story (older item).</p>}
    {second && <Findings found={second} title="Second opinion · local Gemma" />}
    <div className="row-btns">
      <button type="button" className="btn ghost" disabled={disabled || busy} onClick={run}>
        {busy ? 'Checking the story…' : 'Second opinion (local Gemma)'}
      </button>
      {(saved || second) && <button type="button" className="btn ghost" onClick={copyRefine}>Copy prompt to refine</button>}
      {note && <span className="small muted">{note}</span>}
    </div>
    {error && <p className="banner error" role="alert">{error}</p>}
  </div>
}

// who is in the story (lines and comic frames), in order of appearance
function speakersOf(item) {
  const found = []
  const add = (who) => { if (who && !found.includes(who)) found.push(who) }
  add(item.anchor)
  for (const panel of item.panels || []) {
    for (const t of panel.lines || []) add(t.who)
    for (const f of panel.frames || []) { for (const c of f.cast || []) add(c.who); for (const t of f.lines || []) add(t.who) }
  }
  return found
}

function Face({ who, people, size = 44 }) {
  const c = people[who]
  return <span className="dd-face" title={c?.name || who}>
    {c?.image ? <img src={api.scriptImage(c.image)} alt="" style={{ width: size, height: size }} />
      : <span className="dd-face-blank" style={{ width: size, height: size }}>?</span>}</span>
}

function Line({ turn, people, extra, edit }) {
  const [editing, setEditing] = useState(false)
  const [words, setWords] = useState(turn.line)
  const [who, setWho] = useState(turn.who)
  const recovery = useRecovery(edit?.key, { words: turn.line, who: turn.who }, value => {
    setWords(value.words); setWho(value.who); setEditing(true)
  })
  const [busy, setBusy] = useState(false)
  useEffect(() => { setWords(turn.line); setWho(turn.who) }, [turn.line, turn.who])
  const save = () => {
    setBusy(true)
    edit.save(words, who !== turn.who ? who : null).then(() => setEditing(false)).finally(() => setBusy(false))
  }
  return <div className="dd-line"><Face who={turn.who} people={people} />
    <div className="dd-line-body"><strong>{people[turn.who]?.name || turn.who}</strong>
      {(turn.reaction || extra) && <span className="muted small"> · {[REACTION[turn.reaction], extra].filter(Boolean).join(' · ')}</span>}
      {edit && !editing && <button type="button" className="btn ghost sm" title="Edit this line" aria-label="Edit this line"
        onClick={() => setEditing(true)}>✎</button>}
      {recovery.notice}
      {editing ? <div className="row-btns">
        <select value={who} onChange={(e) => { setWho(e.target.value); recovery.backup({ words, who: e.target.value }) }} aria-label="Speaker">
          {edit.cast.map((id) => <option key={id} value={id}>{people[id]?.name || id}</option>)}</select>
        <input value={words} maxLength={90} onChange={(e) => { setWords(e.target.value); recovery.backup({ words: e.target.value, who }) }} aria-label="Line" />
        <button type="button" className="btn sm" disabled={busy || !words.trim()} onClick={save}>Save</button>
        <button type="button" className="btn ghost sm" onClick={() => { recovery.discard(); setEditing(false); setWords(turn.line); setWho(turn.who) }}>Cancel</button>
      </div> : <div>"{turn.line}"</div>}</div></div>
}

// who talks on the cover: the item's own anchor, else its first speaker, else the series anchor (older items)
function coverSpeaker(item, series) {
  return item.anchor || speakersOf(item)[0] || series.anchor
}

function PageFacts({ item, panel }) {
  const s = item.sources?.[panel.source]
  return <div className="small">
    {panel.fact && <div><span className="dd-chip">Fact</span> {panel.fact}</div>}
    {panel.claim && <div><span className="dd-chip">Claim</span> {panel.claim} → <strong>{panel.answer ? 'SACH' : 'JHOOTH'}</strong></div>}
    {panel.number && <div><span className="dd-chip">Big number</span> <strong>{panel.number}</strong> {panel.number_label}</div>}
    {panel.year && <div><span className="dd-chip">Year</span> {panel.year}</div>}
    {panel.steps && <ol>{panel.steps.map((step, k) => <li key={k}>{step}</li>)}</ol>}
    {panel.stamp && <div><span className="dd-chip">Stamp</span> {panel.stamp}</div>}
    {s && <div className="muted">Source: <a href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a></div>}
  </div>
}

// the story as it will be drawn: page by page, who says what
function Script({ item, series, people, edit }) {
  const comic = item.format === 'comic'
  const lanes = { news: 'News', politics: 'Politics & policy', sports: 'Sports', trending: 'Trending', local: 'Local', money: 'Money & rules',
    science: 'Science', weather: 'Weather', history: 'History', offbeat: 'Offbeat' }
  let page = 1
  return <div className="dd-script">
    {!comic && <div className="dd-page"><div className="dd-page-head">Page {page++} · cover</div>
      <ol className="small">{item.panels.map((p, k) => <li key={k}>{item.format === 'sach_jhooth' ? p.claim : p.title}</li>)}</ol>
      {coverSpeaker(item, series) && <Line turn={{ who: coverSpeaker(item, series), line: item.intro || 'Chalo, aaj ki dose shuru karte hain!' }}
        people={people} extra="pointing" />}</div>}
    {item.panels.map((panel, k) => <div key={k}>
      {item.format === 'sach_jhooth' && <div className="dd-page"><div className="dd-page-head">Page {page++} · the question</div>
        <div className="small">{panel.claim}</div>
        {coverSpeaker(item, series) && <Line turn={{ who: coverSpeaker(item, series), line: 'Tumhara guess kya hai? Comment mein likho!' }} people={people} />}</div>}
      <div className="dd-page">
        <div className="dd-page-head">Page {page++} · {lanes[panel.lane] || panel.lane} · <strong>{panel.title}</strong></div>
        <PageFacts item={item} panel={panel} />
        {(panel.lines || []).map((t, n) => <Line key={n} turn={t} people={people}
          edit={edit && { key: `daily/${edit.id}/${k}/${n}`, cast: edit.cast, save: (line, who) => edit.save({ panel: k, index: n, line, who }) }} />)}
        {comic && (panel.frames || []).map((f, n) => <div key={n} className="dd-frame">
          <div className="dd-frame-head small"><strong>Frame {n + 1}</strong> · in it:
            {(f.cast || []).map((c) => <span key={c.who} className="dd-who"><Face who={c.who} people={people} size={28} />
              {people[c.who]?.name || c.who}{(c.pose || c.reaction) && <span className="muted"> ({[c.pose?.replace('_', ' '), c.reaction].filter(Boolean).join(', ')})</span>}</span>)}</div>
          {f.narration && <div className="dd-narration small">{f.narration}</div>}
          {(f.lines || []).map((t, m) => <Line key={m} turn={{ ...t, reaction: (f.cast || []).find((c) => c.who === t.who)?.reaction }} people={people}
            edit={edit && { key: `daily/${edit.id}/${k}/${n}/${m}`, cast: edit.cast, save: (line, who) => edit.save({ panel: k, frame: n, index: m, line, who }) }} />)}
        </div>)}
      </div></div>)}
    <div className="dd-page"><div className="dd-page-head">Caption</div>
      <div className="small"><strong>{item.caption?.hook}</strong><div>{item.caption?.body}</div>
        <div className="muted">{(item.caption?.hashtags || []).join(' ')}</div></div></div>
  </div>
}

function Recast({ entry, series, people, onChanged, setError }) {
  const used = speakersOf(entry.item)
  const cast = series.cast || []
  if (!used.length) return null
  const drop = (who) => api.dropDailyDoseCharacter(entry.id, who).then(onChanged).catch((err) => setError(err.message))
  return <div className="row-btns small"><strong>Characters</strong> ({used.length}/3):
    {used.map((who) => <span key={who} className="dd-who"><Face who={who} people={people} size={28} />
      <select aria-label={`Swap ${people[who]?.name || who}`} value={who}
        onChange={(e) => api.recastDailyDose(entry.id, who, e.target.value).then(onChanged).catch((err) => setError(err.message))}>
        <option value={who}>{people[who]?.name || who}</option>
        {cast.filter((id) => !used.includes(id)).map((id) => <option key={id} value={id}>swap for {people[id]?.name || id}</option>)}
      </select>
      {used.length > 1 && <button type="button" className="btn ghost sm" title={`Remove ${people[who]?.name || who} from this story`}
        aria-label={`Remove ${people[who]?.name || who}`} onClick={() => drop(who)}>✕</button>}</span>)}
  </div>
}

const dateLabel = new Intl.DateTimeFormat('en-GB', {
  weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC',
})

function reviewWeeks(entries) {
  const weeks = new Map()
  for (const entry of entries) {
    const day = entry.item?.researched_at
    const date = new Date(`${day}T00:00:00Z`)
    const valid = Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === day
    if (valid) date.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7)
    const key = valid ? date.toISOString().slice(0, 10) : ''
    if (!weeks.has(key)) {
      const start = valid ? dateLabel.format(date) : ''
      date.setUTCDate(date.getUTCDate() + 6)
      weeks.set(key, { key, label: valid ? `${start} – ${dateLabel.format(date)}` : 'Extraction date unknown',
        count: 0, days: new Map() })
    }
    const week = weeks.get(key)
    const dayKey = valid ? day : ''
    if (!week.days.has(dayKey)) week.days.set(dayKey, [])
    week.days.get(dayKey).push(entry)
    week.count++
  }
  return [...weeks.values()].sort((a, b) => b.key.localeCompare(a.key))
}

function ReviewList({ entries, ...props }) {
  const weeks = reviewWeeks(entries)
  return <details className="dd-review" open>
    <summary>Options to review · {entries.length}</summary>
    <p className="small muted">Newest extraction dates first. Skip hides a story until you bring it back.</p>
    {weeks.map((week, index) => <details key={week.key} className="card dd-week" open={index === 0}>
      <summary>{week.label} · {week.count}</summary>
      {[...week.days.keys()].sort().reverse().map((day, dayIndex) => <details key={day} className="dd-day" open={dayIndex === 0}>
        <summary>{day ? <time dateTime={day}>{dateLabel.format(new Date(day))}</time> : 'Undated'}
          {' · '}{week.days.get(day).length}</summary>
        {week.days.get(day).map(entry => entry.item
          ? <Item key={entry.id} entry={entry} {...props} />
          : <div key={entry.id} className="banner error">{entry.id} · Invalid story file</div>)}
      </details>)}
    </details>)}
  </details>
}

function Item({ entry, formats, series, people, onChanged }) {
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [url, setUrl] = useState(entry.url || '')
  const [copied, setCopied] = useState(false)
  const act = (name, promise) => {
    setBusy(name); setError('')
    return promise.then(onChanged).catch((e) => setError(e.message)).finally(() => setBusy(''))
  }
  const item = entry.item
  const drawn = entry.files.length > 0
  const designStale = JSON.stringify(entry.design || null) !== JSON.stringify(entry.rendered_design || null)
  const open = entry.status !== 'published'
  const skipped = entry.status === 'skipped'
  return <div className="dd-story">
    <button type="button" className="btn ghost sm dd-skip" disabled={!!busy}
      aria-label={`${skipped ? 'Bring back' : 'Skip'} ${item.heading}`}
      onClick={() => act('skip', api.setDailyDose(entry.id, { status: skipped ? 'queued' : 'skipped' }))}>
      {busy === 'skip' ? 'Saving…' : skipped ? 'Bring back' : 'Skip'}
    </button>
    {error && <div className="banner error" role="alert">{error}</div>}
    <details id={'dose-' + entry.id} className="card form dd-item"><summary className="row-btns"><h3>{item.heading}</h3>
      <span className="muted">{formats[item.format] || item.format} · {entry.ok ? STATUS[entry.status] : 'Needs fixing'}
        {item.theme && ` · ${item.theme}`}{item.researched_at && ` · researched ${item.researched_at}`}</span></summary>
    <Problems problems={entry.problems} />
    {open && <Recast entry={entry} series={series} people={people} onChanged={onChanged} setError={setError} />}
    <details id={'dose-edit-' + entry.id} open={entry.status === 'queued'}><summary>The story: who says what</summary>
      <Script item={item} series={series} people={people}
        edit={open && { id: entry.id, cast: series.cast || [], save: (body) => api.editDailyDoseLine(entry.id, body).then(onChanged).catch((e) => { setError(e.message); throw e }) }} /></details>
    <Review id={entry.id} />
    <PosterDesign key={entry.id} series="daily-dose" entry={entry} disabled={!!busy} onChanged={onChanged} />
    <EditorialReview key={JSON.stringify(item)} id={entry.id} item={item} disabled={!entry.ok || !!busy} />
    <div className="row-btns">
      {entry.ok && entry.status === 'queued' && <button className="btn" disabled={!!busy}
        onClick={() => act('ok', api.setDailyDose(entry.id, { status: 'approved' }))}>Confirm this story</button>}
      {entry.ok && (entry.status === 'approved' || entry.status === 'rendered') && <button className="btn" disabled={!!busy}
        onClick={() => act('draw', api.drawDailyDose(entry.id))}>{busy === 'draw' ? 'Generating…' : drawn ? 'Generate again' : 'Generate pages'}</button>}
      {entry.status === 'approved' && <button className="btn ghost" disabled={!!busy}
        onClick={() => act('undo', api.setDailyDose(entry.id, { status: 'queued' }))}>Not yet</button>}
    </div>
    {entry.status === 'approved' && <p className="small muted">Generate draws the pages on this laptop: each character's
      face for its reaction and available poses. If the GPU is busy, try again after the active job finishes.</p>}
    {drawn && <>
      <div className="showcase-slides">
        {entry.files.map((name) => <a key={name} href={api.dailyDoseFile(entry.id, name, entry.version || entry.caption.length)} target="_blank" rel="noreferrer">
          <img src={api.dailyDoseFile(entry.id, name, entry.version || entry.caption.length)} alt={name} loading="lazy" /></a>)}
      </div>
      <div className="row-btns">
        <OutputControls src={api.dailyDoseZip(entry.id)} pages={entry.files.map(name => api.dailyDoseFile(entry.id, name, entry.version))}
          edit={entry.status !== 'published' ? () => editSection('dose-edit-' + entry.id) : undefined}
          disabled={designStale} label="Download pages + caption" />
        <button className="btn ghost" onClick={() => navigator.clipboard.writeText(entry.caption).then(() => setCopied(true))}>
          {copied ? 'Copied' : 'Copy caption'}</button>
      </div>
      <label>Caption<textarea rows={8} readOnly value={entry.caption} /></label>
      {open && <div className="row-btns">
        <input placeholder="Link to the Instagram post" value={url} onChange={(e) => setUrl(e.target.value)} />
        <button className="btn ghost" disabled={!!busy || designStale} onClick={() => act('post', api.setDailyDose(entry.id, url.trim() ? { url } : { status: 'published' }))}>
          Mark posted</button></div>}
    </>}
  </details>
  </div>
}

function SeriesSettings({ series, characters, onSaved }) {
  const [draft, setDraft] = useState(series)
  const [error, setError] = useState('')
  useEffect(() => setDraft(series), [series])
  const save = () => api.saveDailyDoseSeries({ ...draft, focus: (Array.isArray(draft.focus) ? draft.focus : String(draft.focus || '').split(',')).map((w) => w.trim()).filter(Boolean) }).then(onSaved).then(() => setError('')).catch((e) => setError(e.message))
  const field = (key, label) => <label>{label}
    <input value={draft[key] || ''} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} /></label>
  const cast = draft.cast || []
  const toggle = (id) => {
    const now = cast.includes(id) ? cast.filter((k) => k !== id) : [...cast, id].slice(0, 4)
    setDraft({ ...draft, cast: now, anchor: now.includes(draft.anchor) ? draft.anchor : now[0] || '' })
  }
  return <details className="card" open={!series.cast?.length}><summary>Series settings · cast {series.cast?.length || 0}/4</summary>
    <div className="form">
      {field('name', 'Series name')}
      <div><span className="small muted">Cast (up to 4 design characters; make them in Create → Characters, for example
        with "Make a cast from a theme"):</span>
        <div className="row-btns">{characters.map((c) => <button key={c.id} type="button" className="btn ghost sm"
          aria-pressed={cast.includes(c.id)} onClick={() => toggle(c.id)}>{c.name}</button>)}</div></div>
      <label>Cover speaker when a story names none (each story's first speaker is used otherwise) <select value={draft.anchor || ''} onChange={(e) => setDraft({ ...draft, anchor: e.target.value })}>
        <option value="">pick one of the cast</option>
        {cast.map((id) => <option key={id} value={id}>{characters.find((c) => c.id === id)?.name || id}</option>)}</select></label>
      <label>Focus keywords (comma-separated, up to 6): the research looks for these first, then sweeps the usual lanes
        <input value={Array.isArray(draft.focus) ? draft.focus.join(', ') : (draft.focus || '')} placeholder="e.g. local trains, UPI, jugaad"
          onChange={(e) => setDraft({ ...draft, focus: e.target.value })} /></label>
      {field('signature', 'Signature (footer, right)')}
      {field('tagline', 'Caption last line')}
      <div className="row-btns"><button className="btn" onClick={save}>Save</button></div>
      {error && <div className="banner error">{error}</div>}
      <Prompts />
    </div>
  </details>
}

// The two prompts Claude Code / Codex use (docs/daily-dose/prompts): read, improve and save them here; the next
// /daily-dose run reads the saved text. appeal.md is also the local model's second-opinion rubric.
function Prompts() {
  const names = { 'write.md': 'Writing prompt (hook, script, Instagram appeal)', 'appeal.md': 'Instagram appeal rubric' }
  const [open, setOpen] = useState('')
  const [text, setText] = useState('')
  const [saved, setSaved] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const show = (name) => {
    setError(''); setNote('')
    if (open === name) { setOpen(''); return }
    api.dailyDosePrompt(name).then((r) => { setOpen(name); setText(r.text); setSaved(r.text) }).catch((e) => setError(e.message))
  }
  const save = () => api.saveDailyDosePrompt(open, text).then((r) => { setText(r.text); setSaved(r.text); setNote('Saved: the next /daily-dose run uses it') })
    .catch((e) => setError(e.message))
  return <div><strong>Prompts</strong>
    <p className="small muted">Claude Code and Codex read these files each time they write a Daily Dose (docs/daily-dose/prompts).</p>
    <div className="row-btns">{Object.entries(names).map(([name, label]) => <button key={name} type="button"
      className="btn ghost sm" aria-pressed={open === name} onClick={() => show(name)}>{label}</button>)}</div>
    {open && <div className="form">
      <textarea rows={16} value={text} onChange={(e) => setText(e.target.value)} aria-label={names[open]} />
      <div className="row-btns">
        <button type="button" className="btn" disabled={text === saved} onClick={save}>Save</button>
        <button type="button" className="btn ghost" onClick={() => navigator.clipboard.writeText(text).then(() => setNote('Copied'))}>Copy</button>
        {note && <span className="small muted">{note}</span>}</div></div>}
    {error && <div className="banner error">{error}</div>}
  </div>
}

export default function DailyDose({ openId }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const load = () => api.dailyDose().then(setData).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  useEffect(() => {
    if (!openId || !data) return
    const node = document.getElementById('dose-' + openId)
    if (!node) return
    for (let parent = node; parent; parent = parent.parentElement) {
      if (parent.tagName === 'DETAILS') parent.open = true
    }
    node.scrollIntoView({ block: 'start' })
  }, [openId, !!data])
  if (!data) return <div className="form"><h2>Daily Dose</h2>{error && <div className="banner error">{error}</div>}</div>
  const c = data.cadence
  const label = { research: 'Ready for today\'s dose', post_waiting: 'Post the waiting one first', done_today: 'Done for today' }[c.next]
  const waiting = data.items.filter((e) => e.status !== 'published' && e.status !== 'skipped')
  const skipped = data.items.filter((e) => e.status === 'skipped')
  const people = Object.fromEntries(data.characters.map((c) => [c.id, c]))
  return <div className="form showcase">
    <h2>{data.series.name || 'Daily Dose'}</h2>
    <div className={`rw-cadence ${c.next === 'research' ? 'go' : 'wait'}`}><strong>{label}.</strong> {c.message}
      {' '}Today's suggested format: <em>{c.suggested_name}</em> (the day's news can pick another).</div>
    <details className="card">
      <summary>What we look for · #someofithappensonlyinindia</summary>
      <ul>{c.themes?.map(theme => <li key={theme.name}><strong>{theme.name}</strong> — {theme.angle}</li>)}</ul>
      <p className="small muted">Search all five themes. Skip birthdays and routine events. Shortlist only stories
        with a verified twist and a joke that fits the scene.</p>
    </details>
    <section className="card">
      <h3>Get today's dose</h3>
      <ul className="small">
        <li><strong>Claude Code</strong>: open this project and type <code>/daily-dose</code></li>
        <li><strong>Codex</strong>: ask it to "do today's Daily Dose" (it follows AGENTS.md)</li>
      </ul>
      <p className="small muted">The agent sweeps news, politics, sports, trending, local, money, science, weather, history and
        offbeat stories, asks you which story and format, shows every fact beside its quote for your OK and saves one
        file into {data.inbox}.</p>
      <div className="row-btns"><button className="btn ghost" onClick={load}>Reload</button></div>
      {error && <div className="banner error">{error}</div>}
    </section>
    {waiting.length > 0 && <ReviewList entries={waiting} formats={data.formats} series={data.series}
      people={people} onChanged={load} />}
    {skipped.length > 0 && <details className="card"><summary>Skipped archive · {skipped.length}</summary>
      {skipped.map((entry) => entry.item && <Item key={entry.id} entry={entry} formats={data.formats} series={data.series}
        people={people} onChanged={load} />)}</details>}
    {data.items.length === 0 && <p className="muted small">Nothing researched yet: run /daily-dose.</p>}
    <details className="card"><summary>Posted · {data.history.length}</summary>
      {data.history.map((h) => <div key={h.id} id={'dose-' + h.id} className="small">{h.day} · <strong>{h.heading}</strong> · {data.formats[h.format] || h.format}
        {h.url && <> · <a href={h.url} target="_blank" rel="noreferrer">post</a></>}</div>)}
    </details>
    <SeriesSettings series={data.series} characters={data.characters} onSaved={load} />
  </div>
}
