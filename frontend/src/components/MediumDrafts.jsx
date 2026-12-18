import { useRecovery } from './Recovery.jsx'
import './MediumDrafts.css'
import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Medium drafts: your own stories and poems for Medium, drafted by Claude Code / Codex in your voice
// (docs/medium/voice.md) and kept as Markdown in docs/medium/drafts/. Read, edit, fill in [your detail: …], copy to Medium.

const escape = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
const inline = (s) => escape(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\*(.+?)\*/g, '<em>$1</em>')

/** The small Markdown the drafts use → HTML that Medium keeps when pasted (title, italics, bold, breaks, rules). */
export function draftHtml(text) {
  return text.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean).map((p) => {
    if (p === '---') return '<hr>'
    if (p.startsWith('# ')) return `<h1>${inline(p.slice(2))}</h1>`
    if (p.startsWith('## ')) return `<h2>${inline(p.slice(3))}</h2>`
    if (/^- /m.test(p) && p.split('\n').every((l) => l.startsWith('- ')))
      return `<ul>${p.split('\n').map((l) => `<li>${inline(l.slice(2))}</li>`).join('')}</ul>`
    return `<p>${inline(p.replace(/\s*\n\s*/g, ' '))}</p>`  // Markdown: a wrapped line is one paragraph
  }).join('\n')
}

function Reader({ text }) {
  return <div className="md-reader" dangerouslySetInnerHTML={{ __html: draftHtml(text)
    .replace(/\[your detail[^\]]*\]/gi, (m) => `<mark>${m}</mark>`) }} />
}

function Draft({ name, onSaved }) {
  const [entry, setEntry] = useState(null)
  const [text, setText] = useState('')
  const recovery = useRecovery('medium/' + name, entry?.text, value => { setText(value); setEditing(true) })
  const [editing, setEditing] = useState(false)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    setEntry(null); setEditing(false); setNote(''); setError('')
    api.mediumDraft(name).then((e) => { setEntry(e); setText(e.text) }).catch((e) => setError(e.message))
  }, [name])
  if (error && !entry) return <div className="banner error">{error}</div>
  if (!entry) return <p className="muted small">Loading…</p>
  const save = () => api.saveMediumDraft(name, text).then((e) => { setEntry(e); setText(e.text); setEditing(false); setNote('Saved'); onSaved() })
    .catch((e) => setError(e.message))
  const copy = async () => {
    const plain = entry.publishable
    try {
      await navigator.clipboard.write([new ClipboardItem({
        'text/html': new Blob([draftHtml(plain)], { type: 'text/html' }),
        'text/plain': new Blob([plain], { type: 'text/plain' }) })])
    } catch {
      await navigator.clipboard.writeText(plain)
    }
    setNote(entry.missing.length ? `Copied, but ${entry.missing.length} [your detail] still to fill in` : 'Copied: paste into a new Medium story')
  }
  return <section className="card form">
    <div className="row-btns">
      <span className="small muted">{entry.kind} · {entry.words} words · edited {entry.modified.replace('T', ' ')} · docs/medium/drafts/{entry.name}</span>
    </div>
    {recovery.notice}
    {entry.missing.length > 0 && <div className="banner">Still needs your own memory: {entry.missing.map((m, k) => <div key={k} className="small">{m}</div>)}</div>}
    <div className="row-btns">
      {editing
        ? <><button type="button" className="btn" disabled={text === entry.text} onClick={save}>Save</button>
          <button type="button" className="btn ghost" onClick={() => { recovery.discard(); setText(entry.text); setEditing(false) }}>Cancel</button></>
        : <><button type="button" className="btn" onClick={() => setEditing(true)}>Edit</button>
          <button type="button" className="btn ghost" onClick={copy}>Copy for Medium</button></>}
      {note && <span className="small muted">{note}</span>}
    </div>
    {error && <div className="banner error">{error}</div>}
    {editing
      ? <textarea rows={28} value={text} onChange={e => { setText(e.target.value); recovery.backup(e.target.value) }} aria-label="Draft text" />
      : <Reader text={entry.text} />}
    <p className="small muted">Copy for Medium leaves out the editor notes and puts the AI disclosure first, as Medium asks.</p>
  </section>
}

function NewDraft({ onMade }) {
  const [idea, setIdea] = useState('')
  const [form, setForm] = useState('poem')
  const [title, setTitle] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const prompt = () => api.mediumDraftPrompt(idea, form).then((r) => navigator.clipboard.writeText(r.text))
    .then(() => setNote('Copied: paste it into Claude Code or Codex, then Reload here')).catch((e) => setError(e.message))
  const blank = () => api.newMediumDraft(title).then((e) => { setTitle(''); onMade(e.name) }).catch((e) => setError(e.message))
  return <details className="card form"><summary><strong>New draft</strong></summary>
    <label>What is it about?
      <input value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="e.g. Teen Taal e185-38, the rank-one boy from Kota; or my aunt's tuition days" /></label>
    <div className="row-btns">
      <select value={form} onChange={(e) => setForm(e.target.value)} aria-label="Form">
        <option value="poem">Poem</option><option value="story">Short story</option></select>
      <button type="button" className="btn" disabled={!idea.trim()} onClick={prompt}>Copy prompt for Claude Code / Codex</button>
    </div>
    <label>Or start a blank one yourself
      <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title" /></label>
    <div className="row-btns"><button type="button" className="btn ghost" disabled={!title.trim()} onClick={blank}>Create blank draft</button>
      {note && <span className="small muted">{note}</span>}</div>
    {error && <div className="banner error">{error}</div>}
  </details>
}

function Voice() {
  const [text, setText] = useState(null)
  const [saved, setSaved] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const open = () => api.mediumVoice().then((r) => { setText(r.text); setSaved(r.text) }).catch((e) => setError(e.message))
  const save = () => api.saveMediumVoice(text).then((r) => { setText(r.text); setSaved(r.text); setNote('Saved: the next draft uses it') })
    .catch((e) => setError(e.message))
  return <details className="card form" onToggle={(e) => e.target.open && text === null && open()}>
    <summary><strong>Your voice guide</strong> <span className="small muted">docs/medium/voice.md</span></summary>
    <p className="small muted">Claude Code and Codex read this before writing a draft. Correct it when a draft sounds wrong.</p>
    {text !== null && <>
      <textarea rows={20} value={text} onChange={(e) => setText(e.target.value)} aria-label="Voice guide" />
      <div className="row-btns"><button type="button" className="btn" disabled={text === saved} onClick={save}>Save</button>
        {note && <span className="small muted">{note}</span>}</div></>}
    {error && <div className="banner error">{error}</div>}
  </details>
}

export default function MediumDrafts({ openId = '' }) {
  const [data, setData] = useState(null)
  const [open, setOpen] = useState(openId)
  const [error, setError] = useState('')
  const load = () => api.mediumDrafts().then((d) => { setData(d); setOpen((o) => o || d.drafts[0]?.name || '') })
    .catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  return <div className="form showcase">
    <h2>Medium drafts</h2>
    <p className="muted small">Your stories and poems for Medium, drafted in your voice. Fill in every [your detail], edit until it is yours, then copy it into Medium.</p>
    {error && <div className="banner error">{error}</div>}
    <div className="row-btns"><button type="button" className="btn ghost sm" onClick={load}>Reload</button></div>
    {data && !data.drafts.length && <p className="muted">No drafts yet in {data.folder}.</p>}
    {data && data.drafts.length > 0 && <div className="md-list">
      {data.drafts.map((d) => <button key={d.name} type="button" className={`md-item ${open === d.name ? 'on' : ''}`}
        aria-pressed={open === d.name} onClick={() => setOpen(d.name)}>
        <strong>{d.title}</strong>
        <span className="small muted">{d.kind} · {d.words} words{d.placeholders ? ` · ${d.placeholders} to fill in` : ''}</span>
      </button>)}
    </div>}
    {open && <Draft key={open} name={open} onSaved={load} />}
    <NewDraft onMade={(name) => { setOpen(name); load() }} />
    <Voice />
  </div>
}
