import OutputControls, { editSection } from './OutputControls.jsx'
import { useRecovery } from './Recovery.jsx'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import ReportProblem from './ReportProblem.jsx'
import { StopButton } from './Activity.jsx'
import { ReadyNotice } from './Ready.jsx'

// Hand-drawn whiteboard explainer: topic → editable narration draft → a real-looking hand draws each beat
// (handwritten heading, icons outlined then coloured, code), narrated in the chosen voice.
const BUSY = ['queued', 'running', 'editing']
const STAGES = { queued: 'Waiting for the GPU', narrating: 'Recording the narration', planning: 'Planning the drawings',
  drawing: 'Drawing the board', editing: 'Editing', done: 'Done' }

const DIAGRAMS = [['', 'Icons (no diagram)'], ['flow', 'Steps with arrows'], ['list', 'List'],
  ['table', 'Table'], ['compare', 'Compare two things']]
const DIAGRAM_HINT = {
  flow: 'One step per line (2-4)', list: 'One point per line (2-4)',
  table: 'First line: column names split by |, then one row per line (cells split by |)',
  compare: 'First line: the two names split by |, then one line per point: left | right',
}

// A diagram as editable text and back (one item per line; | between columns).
export function diagramText(diagram) {
  if (!diagram) return ''
  if (diagram.type === 'table') return [diagram.columns, ...diagram.rows].map((row) => row.join(' | ')).join('\n')
  if (diagram.type === 'compare') {
    const rows = Array.from({ length: Math.max(diagram.left.length, diagram.right.length) },
      (_, i) => `${diagram.left[i] || ''} | ${diagram.right[i] || ''}`)
    return [diagram.columns.join(' | '), ...rows].join('\n')
  }
  return diagram.items.join('\n')
}

export function parseDiagram(type, text) {
  if (!type) return null
  const lines = text.split('\n').map((line) => line.trim()).filter(Boolean)
  const cells = (line) => line.split('|').map((cell) => cell.trim())
  if (type === 'table') return { type, columns: cells(lines[0] || ''), rows: lines.slice(1).map(cells) }
  if (type === 'compare') {
    const rows = lines.slice(1).map(cells)
    return { type, columns: cells(lines[0] || ''), left: rows.map((r) => r[0]).filter(Boolean),
      right: rows.map((r) => r[1] || '').filter(Boolean) }
  }
  return { type, items: lines }
}

function SectionEditor({ id, index, beat, line, span, busy, onDone }) {
  const [text, setText] = useState(line)
  const [heading, setHeading] = useState(beat.heading)
  const [keyword, setKeyword] = useState(beat.keyword || '')
  const [icons, setIcons] = useState((beat.icons || []).join(' '))
  const [type, setType] = useState(beat.diagram?.type || '')
  const [diagram, setDiagram] = useState(diagramText(beat.diagram))
  const [continues, setContinues] = useState(!!beat.continues)
  const [error, setError] = useState('')
  useEffect(() => {
    setContinues(!!beat.continues)
    setText(line); setHeading(beat.heading); setKeyword(beat.keyword || ''); setIcons((beat.icons || []).join(' '))
    setType(beat.diagram?.type || ''); setDiagram(diagramText(beat.diagram))
  }, [beat, line])
  const change = { section: index }
  if (text.trim() !== line) change.line = text.trim()
  if (heading.trim() !== beat.heading) change.heading = heading.trim()
  if (keyword.trim() !== (beat.keyword || '')) change.keyword = keyword.trim()
  if (icons.trim() !== (beat.icons || []).join(' ')) change.icons = icons.split(/\s+/).filter(Boolean).slice(0, 3)
  const newDiagram = parseDiagram(type, diagram)
  if (JSON.stringify(newDiagram) !== JSON.stringify(beat.diagram || null)) change.diagram = newDiagram
  if (continues !== !!beat.continues) change.continues = continues
  const changed = Object.keys(change).length > 1
  const save = async () => {
    setError('')
    try { await api.editExplainer(id, change); onDone() } catch (e) { setError(e.message) }
  }
  return <details className="card form">
    <summary>{index + 1}. {beat.continues ? '↳ ' : ''}{beat.heading} <span className="muted">· {span[0].toFixed(1)}-{span[1].toFixed(1)} s
      {beat.diagram ? ` · ${beat.diagram.type}` : ''}{beat.continues ? ' · same board' : ''}</span></summary>
    {error && <div className="banner error">{error}</div>}
    <label>Narration (one sentence; only this line is re-recorded)
      <input value={text} maxLength={240} disabled={busy} onChange={(e) => setText(e.target.value)} /></label>
    <div className="row-btns">
      <label>{continues ? 'Label (under its icons)' : 'Heading'}<input value={heading} maxLength={60} disabled={busy} onChange={(e) => setHeading(e.target.value)} /></label>
      <label>Red word<input value={keyword} maxLength={30} disabled={busy} onChange={(e) => setKeyword(e.target.value)} /></label>
    </div>
    {index > 0 && !type && <label className="checkline"><input type="checkbox" checked={continues} disabled={busy}
      onChange={(e) => setContinues(e.target.checked)} /><span>Add to the board before (same idea; up to 3 per board)</span></label>}
    <label>Drawing<select value={type} disabled={busy} onChange={(e) => setType(e.target.value)}>
      {DIAGRAMS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
    {type ? <label>{DIAGRAM_HINT[type]}<textarea rows={4} value={diagram} disabled={busy}
      onChange={(e) => setDiagram(e.target.value)} /></label>
      : <label>Icons (up to 3 emoji)<input value={icons} disabled={busy} onChange={(e) => setIcons(e.target.value)} /></label>}
    <button className="btn small" disabled={busy || !changed || !heading.trim()} onClick={save}>
      Re-make this section</button>
  </details>
}

export default function ExplainerStudio({ seed = null, openId = null }) {
  const [topic, setTopic] = useState('')
  useEffect(() => { if (seed?.brief) setTopic(seed.brief) }, [seed])  // from "Start from an idea"
  const [text, setText] = useState('')
  const [title, setTitle] = useState('')
  const recovery = useRecovery('explainer', { topic: '', title: '', text: '' }, value => {
    setTopic(value.topic); setTitle(value.title); setText(value.text)
  })
  const backup = patch => recovery.backup({ topic, title, text, ...patch })
  const [voice, setVoice] = useState('kokoro:af_heart')
  const [landscape, setLandscape] = useState(true)
  const [voices, setVoices] = useState({ saved: [], presets: [] })
  const [items, setItems] = useState([])
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [ideas, setIdeas] = useState([])
  const loadIdeas = () => api.explainerIdeas().then(({ items: found }) => setIdeas(found)).catch(() => {})
  useEffect(() => { loadIdeas() }, [])
  const pickIdea = (idea) => {
    setTopic(`${idea.topic}. ${idea.angle}`.slice(0, 300)); setTitle(idea.topic.slice(0, 80))
    api.setExplainerIdea(idea.id, 'used').then(loadIdeas).catch(() => {})
  }
  const timer = useRef(null)
  const load = useCallback(() => api.explainers().then(({ items: found }) => setItems(found)).catch((e) => setError(e.message)), [])
  useEffect(() => {
    load()
    api.scriptShorts().then((data) => setVoices((v) => ({ ...v, presets: data.kokoro_voices ?? [] }))).catch(() => {})
    api.voices().then(({ voices: found }) => setVoices((v) => ({ ...v,
      saved: found.filter((item) => item.builds?.some((build) => build.prompt)) }))).catch(() => {})
  }, [load])
  useEffect(() => {
    if (openId) document.getElementById(`explainer-${openId}`)?.scrollIntoView({ behavior: 'smooth' })
  }, [openId, items.length])
  const running = items.some((item) => BUSY.includes(item.status))
  useEffect(() => {
    clearTimeout(timer.current)
    if (running) timer.current = setTimeout(load, 2000)
    return () => clearTimeout(timer.current)
  }, [items, load, running])
  const draft = async () => {
    setBusy('draft'); setError('')
    try {
      const result = await api.draftExplainerScript(topic)
      backup({ text: result.text, title: result.title })
      setText(result.text); setTitle(result.title)
    } catch (e) { setError(e.message) }
    setBusy('')
  }
  const make = async () => {
    setBusy('make'); setError('')
    try { await api.startExplainer({ text, voice, landscape, title }); recovery.discard(); load() } catch (e) { setError(e.message) }
    setBusy('')
  }
  const lines = text.split('\n').filter((line) => line.trim()).length
  return <div className="explainer-studio form">
    <h2>Whiteboard explainer</h2>
    <p className="muted">A hand draws each idea while the narration plays: handwritten headings, icons outlined then
      coloured, code written out. One beat per sentence, about 45-75 seconds.</p>
    {error && <div className="banner error">{error}</div>}
    <ReadyNotice areas={['machine', 'video', 'voice']} />
    {ideas.length > 0 && <details className="card" open><summary>Topic ideas from your newsletters · {ideas.length}</summary>
      <p className="small muted">Only the topic comes from the newsletter; the script is drafted here from scratch. Check
        every fact before you make the video.</p>
      <ul className="recent-list">{ideas.map((idea) => <li key={idea.id}>
        <span><strong>{idea.topic}</strong><br /><span className="small">{idea.angle}</span><br />
          <span className="small muted">Seen in {idea.sender}: “{idea.subject}” · {idea.added}</span></span>
        <button className="btn sm" onClick={() => pickIdea(idea)}>Use</button>
        <button className="btn ghost sm" onClick={() => api.setExplainerIdea(idea.id, 'dropped').then(loadIdeas)}>Drop</button>
      </li>)}</ul>
    </details>}
    <section className="card form">
      {recovery.notice}
      <label>Topic<div className="row-btns"><input value={topic} maxLength={300} placeholder="What is a database management system?"
        onChange={(event) => { setTopic(event.target.value); backup({ topic: event.target.value }) }} />
        <button className="btn" disabled={topic.trim().length < 3 || !!busy} onClick={draft}>
          {busy === 'draft' ? 'Drafting…' : 'Draft a script'}</button></div></label>
      <label>Title<input value={title} maxLength={80} onChange={(event) => { setTitle(event.target.value); backup({ title: event.target.value }) }} /></label>
      <label>Narration — one sentence per beat; check every fact before making the video
        <textarea rows={8} value={text} maxLength={2000} onChange={(event) => { setText(event.target.value); backup({ text: event.target.value }) }}
          placeholder="Or paste your own script here." /></label>
      <div className="row-btns">
        <select value={voice} onChange={(event) => setVoice(event.target.value)}>
          {voices.saved.length > 0 && <optgroup label="Your voices">
            {voices.saved.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</optgroup>}
          <optgroup label="Preset voices">
            {(voices.presets.length ? voices.presets : [{ id: 'kokoro:af_heart', name: 'Heart' }]).map((item) =>
              <option key={item.id} value={item.id}>{item.name}</option>)}</optgroup>
        </select>
        <label className="check"><input type="radio" checked={landscape} onChange={() => setLandscape(true)} /> 16:9</label>
        <label className="check"><input type="radio" checked={!landscape} onChange={() => setLandscape(false)} /> 9:16</label>
        <button className="btn primary" disabled={text.trim().length < 10 || !!busy} onClick={make}>
          Make the explainer{lines ? ` (${lines} beats)` : ''}</button>
      </div>
    </section>
    {items.map((item) => <section key={item.id} id={`explainer-${item.id}`} className={`card form${item.id === openId ? ' highlight' : ''}`}>
      <div className="row-btns"><strong>{item.title || 'Explainer'}</strong>
        <span className="muted">{item.status === 'failed' ? `Failed: ${item.error}`
          : item.status === 'done' ? `${item.result?.seconds} s` : `${STAGES[item.stage] || item.stage} · ${Math.round((item.progress || 0) * 100)}%`}</span>
        {BUSY.includes(item.status) && <StopButton kind={item.status === 'editing' ? 'explainer_edit' : 'explainer'}
          id={item.id} running={item.status !== 'queued'} onStopped={load} />}</div>
      {item.edit_error && item.status === 'done' && <p className="banner error">That edit did not work:
        {' '}{item.edit_error} <ReportProblem kind="explainer" id={item.id} /></p>}
      {item.status === 'failed' && <ReportProblem kind="explainer" id={item.id} />}
      {['done', 'editing'].includes(item.status) && item.result && <>
        <video controls className={item.landscape ? 'explainer-video' : 'explainer-video portrait'}
          src={`${api.explainerVideo(item.id)}?v=${item.edits || 0}`} />
        <div className="row-btns"><OutputControls src={`${api.explainerVideo(item.id)}?v=${item.edits || 0}`}
          label="Download video" edit={item.result.beats ? () => editSection('beats-' + item.id) : undefined} />
          {item.result?.chapters && <button className="btn ghost"
            onClick={() => navigator.clipboard.writeText(item.result.chapters)}>Copy YouTube chapters</button>}</div>
        {item.result.beats && <details id={'beats-' + item.id}>
          <summary>Edit sections</summary>
          <p className="muted">Each change re-draws only that section (and the fade into the next one).</p>
          {item.result.beats.map((beat, index) => <SectionEditor key={`${index}-${item.edits || 0}`} id={item.id}
            index={index} beat={beat} line={item.result.lines[index]} span={item.result.spans[index]}
            busy={item.status !== 'done'} onDone={load} />)}
        </details>}
      </>}
    </section>)}
  </div>
}
