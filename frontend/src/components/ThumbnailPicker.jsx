import { useState } from 'react'
import { api } from '../api.js'

const STYLE_NAMES = { bottom: 'Title at the bottom', cutout: 'Cut-out', left: 'Title on the left', clean: 'No text' }
const clock = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`

// Thumbnail variations side by side: the best frames of the video × each title style (backend studio.thumbnail_options).
// source = { cut_token } (the full cut being reviewed) or { export } (a finished export).
export default function ThumbnailPicker({ source, text, chosen, onPick, disabled, hint }) {
  const [state, setState] = useState({ busy: false, error: '', options: null, text: '' })
  const ready = !!(source?.cut_token || source?.export)
  const compare = async () => {
    setState((current) => ({ ...current, busy: true, error: '' }))
    try {
      const found = await api.scriptThumbnails({ ...source, text })
      setState({ busy: false, error: '', options: found.options, text })
    } catch (e) {
      setState((current) => ({ ...current, busy: false, error: e.message }))
    }
  }
  return <div className="thumb-picker">
    <div className="row-btns">
      <button type="button" className="btn ghost" disabled={disabled || state.busy || !ready} onClick={compare}>
        {state.busy ? 'Drawing thumbnails…' : state.options ? 'Compare again' : 'Compare thumbnails'}</button>
      {!ready && hint && <span className="muted small">{hint}</span>}
      {state.options && state.text !== text && <span className="muted small">The text changed: compare again to see it.</span>}
    </div>
    {state.error && <p className="err small">{state.error}</p>}
    {state.options && <div className="thumb-grid">
      {state.options.map((option) => {
        const on = chosen && Math.abs(chosen.t - option.t) < 0.05 && chosen.style === option.style
        return <button type="button" key={option.name} className={`thumb-choice${on ? ' on' : ''}`}
          disabled={disabled} aria-pressed={on} onClick={() => onPick(option)}
          title={`${STYLE_NAMES[option.style] || option.style} · frame at ${clock(option.t)}`}>
          <img src={option.url} alt={`${STYLE_NAMES[option.style]} at ${clock(option.t)}`} loading="lazy" />
          <span className="small">{clock(option.t)} · {STYLE_NAMES[option.style] || option.style}</span>
        </button>
      })}
    </div>}
  </div>
}
