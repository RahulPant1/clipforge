import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'

export default function SceneAnchors({ job, clip, script, busy, audio, act }) {
  const video = useRef(null)
  const [open, setOpen] = useState(false)
  const [source, setSource] = useState('')
  const [narration, setNarration] = useState('')
  const [editing, setEditing] = useState(null)
  const [saving, setSaving] = useState(false)
  const disabled = busy || saving
  const anchors = clip.options.dub_anchors || []
  const duration = script.pacing !== 'source' ? script.track_duration : null
  const reset = () => { setSource(''); setNarration(''); setEditing(null) }
  const update = async (next) => {
    setSaving(true)
    try {
      await act(() => api.editClip(job.id, clip.index, { options: { ...clip.options, dub_anchors: next } }))
      reset()
    } catch { /* shown by act() */ } finally { setSaving(false) }
  }

  const save = async (event) => {
    event.preventDefault()
    const anchor = { source: Number(source), narration: Number(narration) }
    const next = anchors.filter((_, index) => index !== editing)
    await update([...next, anchor])
  }

  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Manual scene anchors{anchors.length ? ` (${anchors.length})` : ''}</summary>
      {open && <>
        <p className="muted small">Pair a time in the source video with a time in the generated voice track.
          Anchors take priority over nearby automatic cuts.</p>
        <video ref={video} controls playsInline muted preload="metadata" aria-label="Source video for scene anchors"
               style={{ width: '100%', maxWidth: 360 }}
               src={`${api.fileUrl(job.id, 'source.mp4')}#t=${clip.start},${clip.end}`} />
        <form onSubmit={save} className="row-btns">
          <label className="small">Source time (s){' '}
            <input type="number" min={(clip.start + 0.05).toFixed(2)} max={(clip.end - 0.05).toFixed(2)}
                   step="any" required value={source} disabled={disabled} onChange={(event) => setSource(event.target.value)} />
          </label>
          <button type="button" className="btn sm ghost" disabled={disabled}
                  onClick={() => { if (video.current) setSource(video.current.currentTime.toFixed(3)) }}>
            Use video position
          </button>
          <label className="small">Narration time (s){' '}
            <input type="number" min="0.05" max={duration ? duration - 0.05 : undefined}
                   step="any" required value={narration} disabled={disabled}
                   onChange={(event) => setNarration(event.target.value)} />
          </label>
          <button type="button" className="btn sm ghost" disabled={disabled || !script.track}
                  onClick={() => { if (audio.current) setNarration(audio.current.currentTime.toFixed(3)) }}>
            Use voice position
          </button>
          <button className="btn sm" disabled={disabled || (editing === null && anchors.length >= 24)}>
            {editing === null ? 'Add anchor' : 'Save anchor'}
          </button>
          {editing !== null && <button type="button" className="btn sm ghost" onClick={reset}>Cancel</button>}
        </form>
        {anchors.length > 0 && script.pacing === 'scene' &&
          <TimingCompare job={job} clip={clip} busy={disabled} act={act} />}
        {anchors.length > 0 && <ul>
          {anchors.map((anchor, index) => {
            const outside = anchor.source < clip.start + 0.05 || anchor.source > clip.end - 0.05
              || (duration && anchor.narration > duration - 0.05)
            return <li key={`${anchor.source}-${anchor.narration}`}>
              {anchor.source.toFixed(2)} s source → {anchor.narration.toFixed(2)} s narration
              {outside && <span className="small warn"> · outside the current timing</span>}{' '}
              <button className="btn sm ghost" disabled={disabled} onClick={() => {
                setEditing(index)
                setSource(String(anchor.source))
                setNarration(String(anchor.narration))
              }}>Edit</button>{' '}
              <button className="btn sm ghost" disabled={disabled}
                      onClick={() => update(anchors.filter((_, i) => i !== index))}>Remove</button>
            </li>
          })}
        </ul>}
      </>}
    </details>
  )
}

const secs = (t) => `${t.toFixed(2)} s`

// Automatic scene timing vs timing with your anchors: where each scene cut lands in the short (backend
// dub.compare_timing, no render), then the same output range rendered both ways, side by side.
function TimingCompare({ job, clip, busy, act }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [range, setRange] = useState(null)
  const [videos, setVideos] = useState(null)
  const [pending, setPending] = useState(false)
  const current = useRef(null)
  const automatic = useRef(null)
  const key = JSON.stringify(clip.options.dub_anchors)
  useEffect(() => {
    let live = true
    setVideos(null)
    api.dubTiming(job.id, clip.index).then((found) => {
      if (!live) return
      setData(found)
      const moved = found.cuts.find((cut) => Math.abs(cut.shift) >= 0.05)
      const at = moved ? Math.min(moved.automatic, moved.manual) : 0
      setRange((value) => value ?? { start: Math.max(0, Math.floor((at - 2) * 10) / 10), length: 6 })
    }).catch((e) => live && setError(e.message))
    return () => { live = false }
  }, [job.id, clip.index, key])

  const render = async () => {
    setPending(true)
    setVideos(null)
    try {
      const body = { start: Number(range.start), length: Number(range.length) }
      const mine = await act(() => api.exportPreview(job.id, clip.index, { ...body, timing: 'current' }))
      const auto = await act(() => api.exportPreview(job.id, clip.index, { ...body, timing: 'automatic' }))
      const stamp = Date.now()
      setVideos({ current: api.fileUrl(job.id, mine.file, stamp), automatic: api.fileUrl(job.id, auto.file, stamp) })
    } catch { /* shown by act() */ } finally { setPending(false) }
  }
  const playBoth = () => {
    for (const video of [current.current, automatic.current]) {
      if (!video) continue
      video.currentTime = 0
      video.play().catch(() => {})
    }
  }

  if (error) return <p className="err small">{error}</p>
  if (!data) return <p className="muted small">Comparing timing…</p>
  const moved = data.cuts.filter((cut) => Math.abs(cut.shift) >= 0.05).length
  return <details className="timing-compare">
    <summary>Compare with automatic timing ({moved ? `${moved} cut${moved === 1 ? '' : 's'} moved` : 'no cut moved'})</summary>
    {data.cuts.length === 0
      ? <p className="muted small">No scene cuts inside this clip: the anchors only change the pace between them.</p>
      : <table className="small">
        <thead><tr><th>Scene cut (source)</th><th>Automatic</th><th>With your anchors</th><th>Moved</th></tr></thead>
        <tbody>{data.cuts.map((cut) => <tr key={cut.source} className={Math.abs(cut.shift) >= 0.05 ? 'moved' : ''}>
          <td>{secs(cut.source)}</td><td>{secs(cut.automatic)}</td><td>{secs(cut.manual)}</td>
          <td>{Math.abs(cut.shift) < 0.05 ? '—' : `${cut.shift > 0 ? '+' : ''}${cut.shift.toFixed(2)} s`}</td>
        </tr>)}</tbody>
      </table>}
    {data.anchors.some((anchor) => !anchor.used) && <p className="warn small">
      Some anchors are not used: they are outside the clip or the voice track, or too close to another one.</p>}
    {range && <div className="row-btns">
      <label className="small">From (s, in the short){' '}
        <input type="number" min="0" step="0.1" value={range.start} disabled={busy || pending}
          onChange={(event) => { setRange({ ...range, start: event.target.value }); setVideos(null) }} /></label>
      <label className="small">Length (s){' '}
        <input type="number" min="0.5" max="10" step="0.5" value={range.length} disabled={busy || pending}
          onChange={(event) => { setRange({ ...range, length: event.target.value }); setVideos(null) }} /></label>
      <button type="button" className="btn sm ghost" disabled={busy || pending} onClick={render}>
        {pending ? 'Rendering both…' : 'Preview both'}</button>
    </div>}
    {videos && <>
      <div className="timing-videos">
        <figure><video ref={automatic} src={videos.automatic} playsInline controls preload="auto" />
          <figcaption className="small">Automatic</figcaption></figure>
        <figure><video ref={current} src={videos.current} playsInline controls preload="auto" />
          <figcaption className="small">With your anchors</figcaption></figure>
      </div>
      <button type="button" className="btn sm" onClick={playBoth}>Play both</button>
    </>}
  </details>
}
