import { useState } from 'react'

/** One saved piece of work as a picture card: a still (or the video's first frame), the title, a status line,
 * ▶ Play in place when there is a finished video, Open, and an optional Delete. */
export default function MediaCard({ thumb, video, title, sub, onOpen, onDelete, wide = false, deleteTitle = 'Delete' }) {
  const [play, setPlay] = useState(false)
  const [still, setStill] = useState(!!thumb)
  const cls = `story-thumb${wide ? ' wide' : ''}`
  return <div className="card story-card">
    {play && video ? <video className={cls} controls autoPlay src={video} />
      : still ? <img className={cls} alt="" loading="lazy" src={thumb} onError={() => setStill(false)}
        onClick={() => (video ? setPlay(true) : onOpen?.())} />
        : video ? <video className={cls} preload="metadata" muted src={`${video}#t=1`} onClick={() => setPlay(true)} />
          : <div className={`${cls} story-blank`} onClick={onOpen} />}
    <strong>{title}</strong>
    {sub && <span className="small muted">{sub}</span>}
    <div className="row-btns">
      {video && !play && <button className="btn sm" onClick={() => setPlay(true)}>▶ Play</button>}
      {onOpen && <button className="btn ghost sm" onClick={onOpen}>Open</button>}
      {onDelete && <button className="btn ghost sm" title={deleteTitle} onClick={onDelete}>Delete</button>}
    </div>
  </div>
}
