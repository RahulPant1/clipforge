import { useRef, useState } from 'react'
import { api } from '../api.js'
import './OutputControls.css'

export function editSection(id) {
  const node = document.getElementById(id)
  if (!node) return
  if (node.tagName === 'DETAILS') node.open = true
  node.scrollIntoView({ block: 'center' })
  node.querySelector('textarea, input, button, summary')?.focus({ preventScroll: true })
}

// Re-mount for a new render so a scan never follows a different version of the file.
export default function OutputControls(props) {
  return <Controls key={props.src || props.pages?.[0]} {...props} />
}

function Controls({ src, pages, download, edit, label = 'Download', disabled }) {
  const dialog = useRef(null)
  const [preview, setPreview] = useState(false)
  const [busy, setBusy] = useState(false)
  const [checks, setChecks] = useState([])
  const [error, setError] = useState('')
  const scan = async () => {
    setBusy(true); setError(''); setChecks([])
    try { setChecks((await api.checkExport(src)).checks) }
    catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }
  return <div className="output-tools">
    <div className="row-btns" role="group" aria-label="Output controls">
      <button type="button" className="btn ghost sm" onClick={() => { setPreview(true); dialog.current.showModal() }}>Preview</button>
      {edit && <button type="button" className="btn ghost sm" onClick={edit}>Edit</button>}
      {!pages && <button type="button" className="btn ghost sm" disabled={busy || disabled} onClick={scan}>
        {busy ? 'Checking…' : 'Check quality'}</button>}
      {!disabled && <a className="btn sm" href={src} download={download || true}>{label}</a>}
    </div>
    <dialog ref={dialog} className="output-dialog" aria-label="Output preview" onClose={() => setPreview(false)}>
      <button type="button" className="btn ghost sm" onClick={() => dialog.current.close()}>Close preview</button>
      {preview && (pages ? pages.map((url, i) => <img src={url} key={url} alt={'Page ' + (i + 1)} />)
        : src.split('?')[0].endsWith('.wav') ? <audio src={src} controls /> : <video src={src} controls playsInline />)}
    </dialog>
    {error && <p role="alert" className="warn small">{error}</p>}
    {checks.length > 0 && <div role="status" className="quality-results small">
      {checks.map(c => <p key={c.label} className={c.state === 'pass' ? '' : c.state === 'fail' ? 'err' : 'warn'}>
        <strong>{c.label} · {c.state}</strong> {c.detail}</p>)}
    </div>}
  </div>
}
