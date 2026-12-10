import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Daily Dose: light India news and fun facts as a daily Instagram carousel, told by your desi cast. Research is done
// OUTSIDE the app by Claude Code (/daily-dose) or Codex (docs/daily-dose-research.md): each post has its own heading
// and one of seven formats; every fact is a quote from an approved source; you approve, then draw and post.
const STATUS = { queued: 'Not drawn yet', rendered: 'Ready to post', published: 'Posted', skipped: 'Skipped' }

function Problems({ problems }) {
  if (!problems.length) return null
  return <ul className="small rw-problems">
    {problems.map((p, k) => <li key={k} className={p.level}><strong>{p.field || 'item'}</strong>: {p.message}</li>)}
  </ul>
}

function Review({ id }) {
  const [rows, setRows] = useState(null)
  useEffect(() => { api.dailyDoseReview(id).then((r) => setRows(r.rows)).catch(() => setRows([])) }, [id])
  if (!rows) return <p className="muted small">Loading the facts…</p>
  return <details open><summary>Facts beside their quotes · {rows.filter((r) => r.evidence).length}</summary>
    <table className="showcase-table small"><tbody>
      {rows.map((r, k) => <tr key={k}><td><strong>{r.field}</strong><div>{r.shown}</div></td>
        <td>{r.evidence ? <>"{r.evidence}" {r.url && <a href={r.url} target="_blank" rel="noreferrer">{r.source || 'page'}</a>}</>
          : <span className="muted">the cast's own words</span>}</td></tr>)}
    </tbody></table></details>
}

function Item({ entry, formats, onChanged }) {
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
  return <section className="card form">
    <div className="row-btns"><h3>{item.heading}</h3>
      <span className="muted">{formats[item.format] || item.format} · {entry.ok ? STATUS[entry.status] : 'Needs fixing'}</span></div>
    <Problems problems={entry.problems} />
    <Review id={entry.id} />
    {error && <div className="banner error">{error}</div>}
    <div className="row-btns">
      {entry.ok && entry.status !== 'published' && <button className="btn" disabled={!!busy}
        onClick={() => act('draw', api.drawDailyDose(entry.id))}>{busy === 'draw' ? 'Drawing…' : drawn ? 'Draw again' : 'Draw pages'}</button>}
      {entry.status !== 'published' && entry.status !== 'skipped' && <button className="btn ghost" disabled={!!busy}
        onClick={() => act('skip', api.setDailyDose(entry.id, { status: 'skipped' }))}>Skip</button>}
      {entry.status === 'skipped' && <button className="btn ghost"
        onClick={() => act('back', api.setDailyDose(entry.id, { status: drawn ? 'rendered' : 'queued' }))}>Bring back</button>}
    </div>
    {drawn && <>
      <div className="showcase-slides">
        {entry.files.map((name) => <a key={name} href={api.dailyDoseFile(entry.id, name, entry.caption.length)} target="_blank" rel="noreferrer">
          <img src={api.dailyDoseFile(entry.id, name, entry.caption.length)} alt={name} loading="lazy" /></a>)}
      </div>
      <div className="row-btns">
        <a className="btn" href={api.dailyDoseZip(entry.id)}>Download pages + caption</a>
        <button className="btn ghost" onClick={() => navigator.clipboard.writeText(entry.caption).then(() => setCopied(true))}>
          {copied ? 'Copied' : 'Copy caption'}</button>
      </div>
      <label>Caption<textarea rows={8} readOnly value={entry.caption} /></label>
      {entry.status !== 'published' && <div className="row-btns">
        <input placeholder="Link to the Instagram post" value={url} onChange={(e) => setUrl(e.target.value)} />
        <button className="btn ghost" disabled={!!busy} onClick={() => act('post', api.setDailyDose(entry.id, url.trim() ? { url } : { status: 'published' }))}>
          Mark posted</button></div>}
    </>}
  </section>
}

function SeriesSettings({ series, characters, onSaved }) {
  const [draft, setDraft] = useState(series)
  const [error, setError] = useState('')
  useEffect(() => setDraft(series), [series])
  const save = () => api.saveDailyDoseSeries(draft).then(onSaved).then(() => setError('')).catch((e) => setError(e.message))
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
      <label>Anchor (on the cover) <select value={draft.anchor || ''} onChange={(e) => setDraft({ ...draft, anchor: e.target.value })}>
        <option value="">pick one of the cast</option>
        {cast.map((id) => <option key={id} value={id}>{characters.find((c) => c.id === id)?.name || id}</option>)}</select></label>
      {field('signature', 'Signature (footer, right)')}
      {field('tagline', 'Caption last line')}
      <div className="row-btns"><button className="btn" onClick={save}>Save</button></div>
      {error && <div className="banner error">{error}</div>}
    </div>
  </details>
}

export default function DailyDose() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const load = () => api.dailyDose().then(setData).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  if (!data) return <div className="form"><h2>Daily Dose</h2>{error && <div className="banner error">{error}</div>}</div>
  const c = data.cadence
  const label = { research: 'Ready for today\'s dose', post_waiting: 'Post the waiting one first', done_today: 'Done for today' }[c.next]
  const waiting = data.items.filter((e) => e.status !== 'published' && e.status !== 'skipped')
  return <div className="form showcase">
    <h2>{data.series.name || 'Daily Dose'}</h2>
    <div className={`rw-cadence ${c.next === 'research' ? 'go' : 'wait'}`}><strong>{label}.</strong> {c.message}
      {' '}Today's suggested format: <em>{c.suggested_name}</em> (the day's news can pick another).</div>
    <p className="muted">Light India news and fun facts, told by your desi cast in Hinglish: a carousel with its own
      heading every day. Formats: {Object.values(data.formats).join(' · ')}. Every fact is a quote from an approved
      source; no politics, communal or caste topics, crime or its victims; the caption says the characters are
      AI-generated.</p>
    <section className="card">
      <h3>Get today's dose</h3>
      <ul className="small">
        <li><strong>Claude Code</strong>: open this project and type <code>/daily-dose</code></li>
        <li><strong>Codex</strong>: ask it to "do today's Daily Dose" (it follows AGENTS.md)</li>
      </ul>
      <p className="small muted">The agent sweeps news, sports, trending, local, money, science, weather, history and
        offbeat stories, asks you which story and format, shows every fact beside its quote for your OK and saves one
        file into {data.inbox}.</p>
      <div className="row-btns"><button className="btn ghost" onClick={load}>Reload</button></div>
      {error && <div className="banner error">{error}</div>}
    </section>
    {waiting.map((entry) => entry.item && <Item key={entry.id} entry={entry} formats={data.formats} onChanged={load} />)}
    {data.items.length === 0 && <p className="muted small">Nothing researched yet: run /daily-dose.</p>}
    <details className="card"><summary>Posted · {data.history.length}</summary>
      {data.history.map((h) => <div key={h.id} className="small">{h.day} · <strong>{h.heading}</strong> · {data.formats[h.format] || h.format}
        {h.url && <> · <a href={h.url} target="_blank" rel="noreferrer">post</a></>}</div>)}
    </details>
    <SeriesSettings series={data.series} characters={data.characters} onSaved={load} />
  </div>
}
