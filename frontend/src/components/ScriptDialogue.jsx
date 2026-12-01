import { scriptLines } from '../util.js'

// Dialogue scripts: another voice for any line, and a pause before it (the first line's pause is a lead-in).
export default function ScriptDialogue({ text, voice, lineVoices, pauses, options, busy, onChange }) {
  const lines = scriptLines(text)
  if (!voice || lines.length < 2) return null
  const assigned = Object.keys(lineVoices).length + Object.keys(pauses).length
  const set = (kind, index, value) => {
    const next = { ...(kind === 'voice' ? lineVoices : pauses) }
    if (value) next[index] = value
    else delete next[index]
    onChange(kind === 'voice' ? next : lineVoices, kind === 'voice' ? pauses : next)
  }
  return <details className="form">
    <summary>Dialogue: voices and pauses{assigned ? ` · ${assigned} set` : ''}</summary>
    <p className="muted small">Give a character's lines their own voice, and leave a beat before a reply.
      Captions and scene starts follow the spoken words.</p>
    <ol className="script-dialogue">
      {lines.map((line, index) => <li key={index}>
        <span>{line}</span>
        <select aria-label={`Voice for line ${index + 1}`} value={lineVoices[index] ?? ''} disabled={!!busy}
          onChange={(event) => set('voice', index, event.target.value)}>
          <option value="">Narration voice</option>
          {options.filter((item) => item.id !== voice).map((item) =>
            <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
        <label>{index ? 'Pause before' : 'Lead-in'} <input type="number" min="0" max="5" step="0.1"
          value={pauses[index] ?? ''} placeholder="0" disabled={!!busy}
          onChange={(event) => set('pause', index, Math.min(5, Math.max(0, Number(event.target.value) || 0)))} /> s</label>
      </li>)}
    </ol>
  </details>
}
