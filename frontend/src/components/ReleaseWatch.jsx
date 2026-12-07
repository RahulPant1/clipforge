import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Release Watch: GPU Uncle's daily AI release one-pager (+ up to 3 detail pages). The research is done OUTSIDE the
// app by Claude Code (/release-watch) or Codex from approved official sources (docs/release-watch-research.md); each
// researched item lands in the inbox, is checked here (every number must be in a quote from an official page), drawn,
// reviewed and posted by you.
const STATUS = { queued: 'Not drawn yet', rendered: 'Ready to post', published: 'Posted', skipped: 'Skipped' }
const REACTION_LABELS = {
  excited: 'Excited', happy: 'Happy', shocked: 'Shocked', sly: 'Sly wink', suspicious: 'Suspicious',
  unimpressed: 'Unimpressed', confused: 'Confused', sleepy: 'Sleepy',
}

function Problems({ problems }) {
  if (!problems.length) return null
  return <ul className="small rw-problems">
    {problems.map((p, k) => <li key={k} className={p.level}><strong>{p.field || 'item'}</strong>: {p.message}</li>)}
  </ul>
}

function SeriesSettings({ series, hosts, onSaved }) {
  const [draft, setDraft] = useState(series)
  const [error, setError] = useState('')
  useEffect(() => setDraft(series), [series])
  const save = () => api.saveReleaseWatchSeries(draft).then(onSaved).then(() => setError('')).catch((e) => setError(e.message))
  const field = (key, label) => <label>{label}
    <input value={draft[key] || ''} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} /></label>
  return <details className="card"><summary>Series settings</summary>
    <div className="form">
      {field('name', 'Series name')}
      <label>Host <select value={draft.host || ''} onChange={(e) => setDraft({ ...draft, host: e.target.value })}>
        {hosts.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select></label>
      {field('signature', 'Signature line (footer, right)')}
      {field('gpu_test', 'Name of the laptop test box')}
      {field('tagline', 'Footer line')}
      <div className="row-btns"><button className="btn" onClick={save}>Save</button></div>
      {error && <div className="banner error">{error}</div>}
    </div>
  </details>
}

function ItemEditor({ entry, reactions, props, onChanged }) {
  const item = entry.item
  const initial = () => ({ headline: item.headline, quote: item.quote, why: item.why, hype: item.hype_check?.text, hook: item.caption?.hook,
    body: item.caption?.body })
  const [words, setWords] = useState(initial)
  const [url, setUrl] = useState(entry.url || '')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  useEffect(() => { setWords(initial()); setUrl(entry.url || '') }, [entry]) // eslint-disable-line react-hooks/exhaustive-deps
  const run = (what, patch) => {
    setBusy(what); setError('')
    return api.editReleaseWatch(entry.id, patch).then(onChanged).catch((e) => setError(e.message)).finally(() => setBusy(''))
  }
  const field = (key, label, rows = 2) => <label>{label}
    <textarea rows={rows} value={words[key] || ''} onChange={(e) => setWords({ ...words, [key]: e.target.value })} /></label>
  const copy = () => navigator.clipboard.writeText(entry.caption).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) })
  const reaction = item.reaction || ''
  return <div className="form">
    <div className="showcase-slides">
      {entry.files.map((name) => <a key={name} href={api.releaseWatchFile(entry.id, name, entry.version)} target="_blank" rel="noreferrer">
        <img src={api.releaseWatchFile(entry.id, name, entry.version)} alt={name} loading="lazy" /></a>)}
    </div>
    <div className="row-btns">
      <a className="btn" href={api.releaseWatchZip(entry.id)}>Download pages + caption</a>
      <button className="btn ghost" onClick={copy}>{copied ? 'Copied' : 'Copy caption'}</button>
      <label className="inline">Face <select value={reaction} disabled={!!busy}
        onChange={(e) => run('face', { reaction: e.target.value })}>
        {!reaction && <option value="">Default for this kind</option>}
        {reactions.map((r) => <option key={r} value={r}>{REACTION_LABELS[r] || r}</option>)}</select></label>
      <label className="inline">Holds <select value={item.prop || ''} disabled={!!busy}
        onChange={(e) => run('prop', { prop: e.target.value })}>
        <option value="">Nothing</option>
        {Object.entries(props).map(([name, char]) => <option key={name} value={name}>{char} {name}</option>)}</select></label>
      {busy === 'face' && <span className="small muted">Drawing the new face…</span>}
    </div>
    <label>Caption<textarea rows={10} readOnly value={entry.caption} /></label>
    <details><summary>Edit the words</summary>
      <p className="small muted">The same checks run again: a number must still appear in an official quote.</p>
      {field('headline', 'Headline')}
      {field('quote', "GPU Uncle's line (speech bubble)")}
      {field('why', 'Why should you care?')}
      {field('hype', 'Hype check')}
      {field('hook', 'Caption first line')}
      {field('body', 'Caption body', 4)}
      <button className="btn" disabled={!!busy} onClick={() => run('words', words)}>
        {busy === 'words' ? 'Redrawing…' : 'Save and redraw'}</button>
    </details>
    <details><summary>Sources ({item.sources.length})</summary>
      <ul className="small">{item.sources.map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a></li>)}</ul>
    </details>
    <div className="row-btns">
      <input value={url} placeholder="Link to the Instagram post" onChange={(e) => setUrl(e.target.value)} />
      <button className="btn ghost" disabled={!!busy} onClick={() => run('post', { url, status: 'published' })}>Mark posted</button>
      {entry.status === 'published' && <button className="btn ghost" disabled={!!busy}
        onClick={() => run('post', { status: 'rendered', url: '' })}>Not posted after all</button>}
    </div>
    {error && <div className="banner error">{error}</div>}
  </div>
}

export default function ReleaseWatch() {
  const [data, setData] = useState(null)
  const [openId, setOpenId] = useState(null)
  const [drawing, setDrawing] = useState(null)
  const [error, setError] = useState('')
  const load = () => api.releaseWatch().then(setData).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  if (!data) return <div className="form"><h2>Release Watch</h2>{error && <div className="banner error">{error}</div>}</div>
  const draw = (id) => {
    setDrawing(id); setError('')
    api.drawReleaseWatch(id).then((entry) => { setOpenId(entry.id); return load() })
      .catch((e) => setError(e.message)).finally(() => setDrawing(null))
  }
  const setStatus = (id, status) => api.editReleaseWatch(id, { status }).then(load).catch((e) => setError(e.message))
  const open = data.items.find((e) => e.id === openId)
  const host = data.hosts.find((h) => h.id === data.series.host)
  const changed = (entry) => { setOpenId(entry.id); return load() }
  return <div className="form showcase">
    <h2>Release Watch</h2>
    <p className="muted">{host ? host.name : 'Your host'} reacts to one AI release a day: a one-pager plus up to three
      detail pages and a caption. Every fact on the page is a quote from the maker's own blog, docs or model card.</p>
    <section className="card">
      <h3>Get today's release</h3>
      <p className="small">ClipForge does not go online for this. Research it with an agent, then press Reload:</p>
      <ul className="small">
        <li><strong>Claude Code</strong>: open this project and type <code>/release-watch</code></li>
        <li><strong>Codex</strong>: ask it to "do the Release Watch research" (it follows AGENTS.md)</li>
      </ul>
      <p className="small muted">The agent follows docs/release-watch-research.md, uses only the approved sources in
        backend/app/release_sources.json and saves one file into {data.inbox}.</p>
      <div className="row-btns"><button className="btn ghost" onClick={load}>Reload</button></div>
      {error && <div className="banner error">{error}</div>}
    </section>
    {open && open.files.length > 0 && open.item && <section className="card">
      <div className="row-btns"><h3>{open.item.title}</h3><span className="muted">EP. {String(open.episode).padStart(3, '0')} · {STATUS[open.status]}</span>
        <button className="btn sm ghost" onClick={() => setOpenId(null)}>Close</button></div>
      <ItemEditor entry={open} reactions={data.reactions} props={data.props} onChanged={changed} />
    </section>}
    <details className="card" open><summary>Inbox · {data.items.length}</summary>
      {data.items.length === 0 && <p className="muted small">Nothing researched yet.</p>}
      <table className="showcase-table"><tbody>
        {data.items.map((e) => <tr key={e.id}>
          <td><strong>{e.item?.title || e.id}</strong>
            <div className="small muted">{e.item?.maker} · {e.item?.kind} · released {e.item?.released} · by {e.item?.researched_by}</div>
            <Problems problems={e.problems} /></td>
          <td className="small">{e.ok ? STATUS[e.status] : 'Needs fixing'}
            {e.url && <> · <a href={e.url} target="_blank" rel="noreferrer">post</a></>}</td>
          <td className="row-btns">
            {e.files.length > 0 && <button className="btn sm ghost" onClick={() => setOpenId(e.id)}>Open</button>}
            {e.ok && e.status !== 'published' && <button className="btn sm ghost" disabled={!!drawing} onClick={() => draw(e.id)}>
              {drawing === e.id ? 'Drawing…' : e.files.length ? 'Draw again' : 'Draw pages'}</button>}
            {e.status !== 'published' && e.status !== 'skipped' && <button className="btn sm ghost"
              onClick={() => setStatus(e.id, 'skipped')}>Skip</button>}
            {e.status === 'skipped' && <button className="btn sm ghost"
              onClick={() => setStatus(e.id, e.files.length ? 'rendered' : 'queued')}>Bring back</button>}
          </td>
        </tr>)}
      </tbody></table>
    </details>
    <SeriesSettings series={data.series} hosts={data.hosts} onSaved={load} />
  </div>
}
