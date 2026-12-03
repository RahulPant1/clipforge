import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'

// Hand-drawn whiteboard explainer: topic → editable narration draft → a real-looking hand draws each beat
// (handwritten heading, icons outlined then coloured, code), narrated in the chosen voice.
const BUSY = ['queued', 'running']
const STAGES = { queued: 'Waiting for the GPU', narrating: 'Recording the narration', planning: 'Planning the drawings',
  drawing: 'Drawing the board', done: 'Done' }

export default function ExplainerStudio() {
  const [topic, setTopic] = useState('')
  const [text, setText] = useState('')
  const [title, setTitle] = useState('')
  const [voice, setVoice] = useState('kokoro:af_heart')
  const [landscape, setLandscape] = useState(true)
  const [voices, setVoices] = useState({ saved: [], presets: [] })
  const [items, setItems] = useState([])
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const timer = useRef(null)
  const load = useCallback(() => api.explainers().then(({ items: found }) => setItems(found)).catch((e) => setError(e.message)), [])
  useEffect(() => {
    load()
    api.scriptShorts().then((data) => setVoices((v) => ({ ...v, presets: data.kokoro_voices ?? [] }))).catch(() => {})
    api.voices().then(({ voices: found }) => setVoices((v) => ({ ...v,
      saved: found.filter((item) => item.builds?.some((build) => build.prompt)) }))).catch(() => {})
  }, [load])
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
      setText(result.text); setTitle(result.title)
    } catch (e) { setError(e.message) }
    setBusy('')
  }
  const make = async () => {
    setBusy('make'); setError('')
    try { await api.startExplainer({ text, voice, landscape, title }); load() } catch (e) { setError(e.message) }
    setBusy('')
  }
  const lines = text.split('\n').filter((line) => line.trim()).length
  return <div className="explainer-studio form">
    <h2>Whiteboard explainer</h2>
    <p className="muted">A hand draws each idea while the narration plays: handwritten headings, icons outlined then
      coloured, code written out. One beat per sentence, about 45-75 seconds.</p>
    {error && <div className="banner error">{error}</div>}
    <section className="card form">
      <label>Topic<div className="row-btns"><input value={topic} maxLength={300} placeholder="What is a database management system?"
        onChange={(event) => setTopic(event.target.value)} />
        <button className="btn" disabled={topic.trim().length < 3 || !!busy} onClick={draft}>
          {busy === 'draft' ? 'Drafting…' : 'Draft a script'}</button></div></label>
      <label>Title<input value={title} maxLength={80} onChange={(event) => setTitle(event.target.value)} /></label>
      <label>Narration — one sentence per beat; check every fact before making the video
        <textarea rows={8} value={text} maxLength={2000} onChange={(event) => setText(event.target.value)}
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
    {items.map((item) => <section key={item.id} className="card form">
      <div className="row-btns"><strong>{item.title || 'Explainer'}</strong>
        <span className="muted">{item.status === 'failed' ? `Failed: ${item.error}`
          : item.status === 'done' ? `${item.result?.seconds} s` : `${STAGES[item.stage] || item.stage} · ${Math.round((item.progress || 0) * 100)}%`}</span></div>
      {item.status === 'done' && <>
        <video controls className={item.landscape ? 'explainer-video' : 'explainer-video portrait'}
          src={api.explainerVideo(item.id)} />
        <div className="row-btns"><a className="btn ghost" href={api.explainerVideo(item.id)} download>Download MP4</a>
          {item.result?.chapters && <button className="btn ghost"
            onClick={() => navigator.clipboard.writeText(item.result.chapters)}>Copy YouTube chapters</button>}</div>
      </>}
    </section>)}
  </div>
}
