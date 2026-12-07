import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Daily tool post: a design character introduces one ClipForge tool in a 6-slide Instagram carousel + caption.
// Facts come from the guide / model registry, install commands from docs/setup.md (never written by the model).
const STATUS = { queued: 'Not made yet', generated: 'Ready to post', published: 'Posted' }

function SeriesSettings({ series, hosts, onSaved }) {
  const [draft, setDraft] = useState(series)
  const [error, setError] = useState('')
  useEffect(() => setDraft(series), [series])
  const save = () => api.saveShowcaseSeries(draft).then(onSaved).then(() => setError('')).catch((e) => setError(e.message))
  return <details className="card"><summary>Series settings</summary>
    <div className="form">
      <label>Series name <input value={draft.name || ''} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label>
      <label>Host <select value={draft.host || ''} onChange={(e) => setDraft({ ...draft, host: e.target.value })}>
        {hosts.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select></label>
      <label>Link for feature posts (empty = no link)
        <input value={draft.link || ''} placeholder="https://…" onChange={(e) => setDraft({ ...draft, link: e.target.value })} /></label>
      <label>Line on the last slide
        <input value={draft.local_line || ''} onChange={(e) => setDraft({ ...draft, local_line: e.target.value })} /></label>
      <p className="small muted">Model posts link to each model's own project page.</p>
      <div className="row-btns"><button className="btn" onClick={save}>Save</button></div>
      {error && <div className="banner error">{error}</div>}
    </div>
  </details>
}

function PostEditor({ entry, onChanged }) {
  const [text, setText] = useState(entry.text)
  const [url, setUrl] = useState(entry.url || '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  useEffect(() => { setText(entry.text); setUrl(entry.url || '') }, [entry])
  const run = (patch) => {
    setSaving(true); setError('')
    return api.editShowcasePost(entry.id, patch).then(onChanged).catch((e) => setError(e.message))
      .finally(() => setSaving(false))
  }
  const field = (key, label, rows = 2) => <label>{label}
    <textarea rows={rows} value={text[key] || ''} onChange={(e) => setText({ ...text, [key]: e.target.value })} /></label>
  const copy = () => navigator.clipboard.writeText(entry.caption).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) })
  return <div className="form">
    <div className="showcase-slides">
      {entry.files.map((name) => <a key={name} href={api.showcaseFile(entry.id, name, entry.version)} target="_blank" rel="noreferrer">
        <img src={api.showcaseFile(entry.id, name, entry.version)} alt={name} loading="lazy" /></a>)}
    </div>
    <div className="row-btns">
      <a className="btn" href={api.showcaseZip(entry.id)}>Download slides + caption</a>
      <button className="btn ghost" onClick={copy}>{copied ? 'Copied' : 'Copy caption'}</button>
    </div>
    <label>Caption<textarea rows={9} readOnly value={entry.caption} /></label>
    <details><summary>Edit the words</summary>
      {field('hook', 'Speech bubble (slide 1)')}
      {field('what', 'What it does')}
      {field('value', 'Why it helps')}
      <label>Use it for (one per line)<textarea rows={3} value={(text.use_cases || []).join('\n')}
        onChange={(e) => setText({ ...text, use_cases: e.target.value.split('\n') })} /></label>
      {field('caption_hook', 'Caption first line')}
      {field('caption_body', 'Caption body', 4)}
      <label>Hashtags (≤ 5)<input value={(text.hashtags || []).join(' ')}
        onChange={(e) => setText({ ...text, hashtags: e.target.value.split(/\s+/).filter(Boolean) })} /></label>
      <button className="btn" disabled={saving} onClick={() => run({ text })}>{saving ? 'Redrawing…' : 'Redraw the slides'}</button>
    </details>
    <div className="row-btns">
      <input value={url} placeholder="Link to the Instagram post" onChange={(e) => setUrl(e.target.value)} />
      <button className="btn ghost" disabled={saving} onClick={() => run({ url, status: 'published' })}>Mark posted</button>
      {entry.status === 'published' && <button className="btn ghost" disabled={saving}
        onClick={() => run({ status: 'queued', url: '' })}>Make it again later</button>}
    </div>
    {error && <div className="banner error">{error}</div>}
  </div>
}

export default function Showcase() {
  const [data, setData] = useState(null)
  const [openId, setOpenId] = useState(null)
  const [making, setMaking] = useState(null)
  const [error, setError] = useState('')
  const load = () => api.showcase().then(setData).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  if (!data) return <div className="form"><h2>Daily tool post</h2>{error && <div className="banner error">{error}</div>}</div>
  const make = (id) => {
    setMaking(id || 'next'); setError('')
    api.makeShowcasePost(id).then((entry) => { setOpenId(entry.id); return load() })
      .catch((e) => setError(e.message)).finally(() => setMaking(null))
  }
  const byId = Object.fromEntries(data.entries.map((e) => [e.id, e]))
  const next = data.next_up && byId[data.next_up]
  const open = openId && byId[openId]
  const host = data.hosts.find((h) => h.id === data.series.host)
  const changed = (entry) => { setOpenId(entry.id); return load() }
  return <div className="form showcase">
    <h2>Daily tool post</h2>
    <p className="muted">{host ? host.name : 'A character'} introduces one ClipForge tool a day: six Instagram slides and a
      caption. Facts come from the guide and the model list; install steps from the setup docs.</p>
    <section className="card">
      <h3>Next up</h3>
      {next ? <p><strong>{next.name}</strong> · {next.category} · {next.kind === 'model' ? 'model' : 'feature'}</p>
        : <p className="muted">Every tool has a post.</p>}
      <div className="row-btns">
        <button className="btn" disabled={!!making || !next} onClick={() => make(null)}>
          {making === 'next' ? 'Writing and drawing… (~30 s)' : "Make today's post"}</button>
      </div>
      {error && <div className="banner error">{error}</div>}
    </section>
    {open && open.files.length > 0 && <section className="card">
      <div className="row-btns"><h3>{open.name}</h3><span className="muted">{STATUS[open.status]}</span>
        <button className="btn sm ghost" onClick={() => setOpenId(null)}>Close</button></div>
      <PostEditor entry={open} onChanged={changed} />
    </section>}
    <SeriesSettings series={data.series} hosts={data.hosts} onSaved={load} />
    <details className="card" open><summary>Catalog · {data.entries.length}</summary>
      <table className="showcase-table"><tbody>
        {data.entries.map((e) => <tr key={e.id}>
          <td><strong>{e.name}</strong><div className="small muted">{e.category} · {e.kind}</div></td>
          <td className="small">{STATUS[e.status]}{e.url && <> · <a href={e.url} target="_blank" rel="noreferrer">post</a></>}</td>
          <td className="row-btns">
            {e.files.length > 0 && <button className="btn sm ghost" onClick={() => setOpenId(e.id)}>Open</button>}
            {e.status !== 'published' && <button className="btn sm ghost" disabled={!!making} onClick={() => make(e.id)}>
              {making === e.id ? 'Making…' : e.files.length ? 'Make again' : 'Make'}</button>}
          </td>
        </tr>)}
      </tbody></table>
    </details>
  </div>
}
