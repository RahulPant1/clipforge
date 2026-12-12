import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Daily Dose: light India news and fun facts as a daily Instagram carousel, told by your desi cast. Research is done
// OUTSIDE the app by Claude Code (/daily-dose) or Codex (docs/daily-dose-research.md): each post has its own heading
// and one of eight formats (one a 2-3 page comic strip); every fact is a quote from an approved source; you approve, then draw and post.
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
  useEffect(() => { api.dailyDoseReview(id).then((r) => setRows(r.rows)).catch(() => setRows([])) }, [id])
  if (!rows) return <p className="muted small">Loading the facts…</p>
  return <details><summary>Facts beside their quotes · {rows.filter((r) => r.evidence).length}</summary>
    <table className="showcase-table small"><tbody>
      {rows.filter((r) => r.evidence).map((r, k) => <tr key={k}><td><strong>{r.field}</strong><div>{r.shown}</div></td>
        <td>"{r.evidence}" {r.url && <a href={r.url} target="_blank" rel="noreferrer">{r.source || 'page'}</a>}</td></tr>)}
    </tbody></table></details>
}

// who is in the story (lines and comic frames), in order of appearance
function speakersOf(item) {
  const found = []
  const add = (who) => { if (who && !found.includes(who)) found.push(who) }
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

function Line({ turn, people, extra }) {
  return <div className="dd-line"><Face who={turn.who} people={people} />
    <div><strong>{people[turn.who]?.name || turn.who}</strong>
      {(turn.reaction || extra) && <span className="muted small"> · {[REACTION[turn.reaction], extra].filter(Boolean).join(' · ')}</span>}
      <div>"{turn.line}"</div></div></div>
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
function Script({ item, series, people }) {
  const comic = item.format === 'comic'
  const lanes = { news: 'News', sports: 'Sports', trending: 'Trending', local: 'Local', money: 'Money & rules',
    science: 'Science', weather: 'Weather', history: 'History', offbeat: 'Offbeat' }
  let page = 1
  return <div className="dd-script">
    {!comic && <div className="dd-page"><div className="dd-page-head">Page {page++} · cover</div>
      <ol className="small">{item.panels.map((p, k) => <li key={k}>{item.format === 'sach_jhooth' ? p.claim : p.title}</li>)}</ol>
      {series.anchor && <Line turn={{ who: series.anchor, line: item.intro || 'Chalo, aaj ki dose shuru karte hain!' }}
        people={people} extra="pointing" />}</div>}
    {item.panels.map((panel, k) => <div key={k}>
      {item.format === 'sach_jhooth' && <div className="dd-page"><div className="dd-page-head">Page {page++} · the question</div>
        <div className="small">{panel.claim}</div>
        {series.anchor && <Line turn={{ who: series.anchor, line: 'Tumhara guess kya hai? Comment mein likho!' }} people={people} />}</div>}
      <div className="dd-page">
        <div className="dd-page-head">Page {page++} · {lanes[panel.lane] || panel.lane} · <strong>{panel.title}</strong></div>
        <PageFacts item={item} panel={panel} />
        {(panel.lines || []).map((t, n) => <Line key={n} turn={t} people={people} />)}
        {comic && (panel.frames || []).map((f, n) => <div key={n} className="dd-frame">
          <div className="dd-frame-head small"><strong>Frame {n + 1}</strong> · in it:
            {(f.cast || []).map((c) => <span key={c.who} className="dd-who"><Face who={c.who} people={people} size={28} />
              {people[c.who]?.name || c.who}{(c.pose || c.reaction) && <span className="muted"> ({[c.pose?.replace('_', ' '), c.reaction].filter(Boolean).join(', ')})</span>}</span>)}</div>
          {f.narration && <div className="dd-narration small">{f.narration}</div>}
          {(f.lines || []).map((t, m) => <Line key={m} turn={{ ...t, reaction: (f.cast || []).find((c) => c.who === t.who)?.reaction }} people={people} />)}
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
  return <div className="row-btns small">Characters:
    {used.map((who) => <label key={who} className="dd-who"><Face who={who} people={people} size={28} />
      <select value={who} onChange={(e) => api.recastDailyDose(entry.id, who, e.target.value).then(onChanged).catch((err) => setError(err.message))}>
        <option value={who}>{people[who]?.name || who}</option>
        {cast.filter((id) => !used.includes(id)).map((id) => <option key={id} value={id}>swap for {people[id]?.name || id}</option>)}
      </select></label>)}
  </div>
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
  const open = entry.status !== 'published'
  return <details className="card form dd-item"><summary className="row-btns"><h3>{item.heading}</h3>
      <span className="muted">{formats[item.format] || item.format} · {entry.ok ? STATUS[entry.status] : 'Needs fixing'}
        {item.researched_at && ` · researched ${item.researched_at}`}</span></summary>
    <Problems problems={entry.problems} />
    <details open={entry.status === 'queued'}><summary>The story: who says what</summary>
      {open && <Recast entry={entry} series={series} people={people} onChanged={onChanged} setError={setError} />}
      <Script item={item} series={series} people={people} /></details>
    <Review id={entry.id} />
    {error && <div className="banner error">{error}</div>}
    <div className="row-btns">
      {entry.ok && entry.status === 'queued' && <button className="btn" disabled={!!busy}
        onClick={() => act('ok', api.setDailyDose(entry.id, { status: 'approved' }))}>Confirm this story</button>}
      {entry.ok && (entry.status === 'approved' || entry.status === 'rendered') && <button className="btn" disabled={!!busy}
        onClick={() => act('draw', api.drawDailyDose(entry.id))}>{busy === 'draw' ? 'Generating…' : drawn ? 'Generate again' : 'Generate pages'}</button>}
      {entry.status === 'approved' && <button className="btn ghost" disabled={!!busy}
        onClick={() => act('undo', api.setDailyDose(entry.id, { status: 'queued' }))}>Not yet</button>}
      {open && entry.status !== 'skipped' && <button className="btn ghost" disabled={!!busy}
        onClick={() => act('skip', api.setDailyDose(entry.id, { status: 'skipped' }))}>Skip</button>}
      {entry.status === 'skipped' && <button className="btn ghost"
        onClick={() => act('back', api.setDailyDose(entry.id, { status: 'queued' }))}>Bring back</button>}
    </div>
    {entry.status === 'approved' && <p className="small muted">Generate draws the pages on this laptop: each character's
      face for its reaction (the first time ~10 s a face), poses when made. Nothing is posted.</p>}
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
      {open && <div className="row-btns">
        <input placeholder="Link to the Instagram post" value={url} onChange={(e) => setUrl(e.target.value)} />
        <button className="btn ghost" disabled={!!busy} onClick={() => act('post', api.setDailyDose(entry.id, url.trim() ? { url } : { status: 'published' }))}>
          Mark posted</button></div>}
    </>}
  </details>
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
  const skipped = data.items.filter((e) => e.status === 'skipped')
  const people = Object.fromEntries(data.characters.map((c) => [c.id, c]))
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
    {waiting.length > 0 && <h3>Options to review · {waiting.length}</h3>}
    {waiting.length > 1 && <p className="small muted">Read each story, swap a character if you like, then Confirm the
      one to post today and Generate its pages. The others stay here for the next days (or Skip them).</p>}
    {waiting.map((entry) => entry.item && <Item key={entry.id} entry={entry} formats={data.formats} series={data.series}
      people={people} onChanged={load} />)}
    {skipped.length > 0 && <details className="card"><summary>Skipped · {skipped.length}</summary>
      {skipped.map((entry) => entry.item && <Item key={entry.id} entry={entry} formats={data.formats} series={data.series}
        people={people} onChanged={load} />)}</details>}
    {data.items.length === 0 && <p className="muted small">Nothing researched yet: run /daily-dose.</p>}
    <details className="card"><summary>Posted · {data.history.length}</summary>
      {data.history.map((h) => <div key={h.id} className="small">{h.day} · <strong>{h.heading}</strong> · {data.formats[h.format] || h.format}
        {h.url && <> · <a href={h.url} target="_blank" rel="noreferrer">post</a></>}</div>)}
    </details>
    <SeriesSettings series={data.series} characters={data.characters} onSaved={load} />
  </div>
}
