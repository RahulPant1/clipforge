import Hardware, { Estimate, estimates } from './Hardware.jsx'
import { useEffect, useRef, useState } from 'react'
import { FINISHED, useRecent, when } from '../recent.js'
import { api } from '../api.js'

// Everything ClipForge is doing, in one place (backend activity.py): video jobs and the one shared background queue
// (stories, explainers, Studio drafts, storyboard images, character steps). Each queue advances independently.

export function useActivity(intervalMs = 4000) {
  const [data, setData] = useState(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    const samples = new Map()
    const load = () => api.activity().then(result => {
      if (alive) setData({ ...result, items: estimates(result.items, samples, Date.now()) })
    }).catch(() => {})
    load()
    const timer = setInterval(load, intervalMs)
    return () => { alive = false; clearInterval(timer) }
  }, [intervalMs, tick])
  return [data, () => setTick((n) => n + 1)]
}

// Stop one queued or running item (backend POST /api/activity/stop). Waiting work is put back at once; running work
// stops at its next safe point: seconds during image/video generation, after the current piece for an encode or a
// voice. A story edit keeps the shots it already rendered for "Try again".
const stoppedByYou = new Set()  // kind:id — no "finished" notification for work you stopped

export function StopButton({ kind, id, running = true, onStopped, className = 'btn ghost sm' }) {
  const [state, setState] = useState('')
  const stop = () => {
    const what = kind === 'story_edit' ? ' Shots already rendered are kept: "Try again" continues from them.' : ''
    if (running && !window.confirm(`Stop this?${what} It stops at the next safe point.`)) return
    setState('stopping')
    stoppedByYou.add(`${kind}:${id}`)
    api.stopWork(kind, id)
      .then((result) => { setState(result.state); onStopped?.(result.state) })
      .catch((error) => { setState(''); window.alert(error.message) })
  }
  return <button type="button" className={className} disabled={state === 'stopping'} onClick={stop}>
    {state === 'stopping' ? 'Stopping…' : 'Stop'}
  </button>
}

// A browser notification when long work finishes or fails while you are in another tab or app. Opt-in (the
// browser asks once); remembered in localStorage. Work shorter than LONG_MS gets no notification.
const NOTIFY_KEY = 'clipforge.notify'
const LONG_MS = 60_000
const canNotify = () => typeof Notification !== 'undefined'

export function useFinishNotifications(data, onOpen) {
  const seen = useRef(new Map())  // kind:id → {item, since}
  const open = useRef(onOpen)
  open.current = onOpen
  useEffect(() => {
    if (!data) return
    const now = Date.now()
    const current = new Map()
    for (const item of data.items || []) {
      const key = `${item.kind}:${item.id}`
      current.set(key, { item, since: seen.current.get(key)?.since ?? now })
    }
    const enabled = canNotify() && Notification.permission === 'granted' && localStorage.getItem(NOTIFY_KEY) === 'on'
    for (const [key, { item, since }] of seen.current) {
      if (current.has(key)) continue
      if (stoppedByYou.delete(key) || !enabled || item.state === 'stopping' || now - since < LONG_MS) continue
      if (document.visibilityState === 'visible' && document.hasFocus()) continue  // you are looking at it
      const problem = (data.attention || []).find((entry) => entry.id === item.id)
      const title = `${item.kind_label || 'Work'} ${problem ? 'needs you' : 'finished'}`
      const note = new Notification(title, { body: [item.label, problem?.text].filter(Boolean).join(' · '),
        tag: key })
      note.onclick = () => { window.focus(); if (item.open) open.current(item.open); note.close() }
    }
    seen.current = current
  }, [data])
}

function NotifyToggle() {
  const [on, setOn] = useState(() => canNotify() && Notification.permission === 'granted'
    && localStorage.getItem(NOTIFY_KEY) === 'on')
  if (!canNotify()) return null
  const toggle = async (event) => {
    const want = event.target.checked
    if (want && Notification.permission !== 'granted' && (await Notification.requestPermission()) !== 'granted') {
      window.alert('The browser blocked notifications for this page: allow them in the site settings first.')
      return
    }
    localStorage.setItem(NOTIFY_KEY, want ? 'on' : 'off')
    setOn(want)
  }
  return <label className="activity-notify small">
    <input type="checkbox" checked={on} onChange={toggle} />
    Notify me when long work (over a minute) finishes or fails while I am in another tab
  </label>
}

// Finished work that needs a person (backend activity.attention): failed jobs, clips waiting for review, story
// checks the automatic retakes could not fix. Dismiss hides an item until what is wrong changes.
function NeedsYou({ items, onOpen, onDismissed }) {
  if (!items?.length) return null
  const dismiss = (key) => api.dismissAttention(key).then(onDismissed).catch(() => {})
  return (
    <section className="card activity">
      <h2>Needs you · {items.length}</h2>
      <ol className="activity-list">
        {items.map((item) => (
          <li key={item.key} className="activity-item attention">
            <div>
              <strong>{item.kind_label}</strong>{item.label ? ` · ${item.label}` : ''}
              <div className="small">{item.text}</div>
            </div>
            <span>
              {item.open && <button type="button" className="btn ghost sm" onClick={() => onOpen(item.open)}>Open</button>}
              <button type="button" className="btn ghost sm" onClick={() => dismiss(item.key)}>Dismiss</button>
            </span>
          </li>
        ))}
      </ol>
    </section>
  )
}

function Finished({ enabled, jobs, onOpen }) {
  const day = Date.now() - 24 * 3600 * 1000
  const done = useRecent(enabled, jobs, Infinity).filter((item) => item.at > day && FINISHED.includes(item.status))
  return <section className="card activity">
    <h3>Finished in the last 24 hours</h3>
    {done.length === 0 ? <p className="muted">Nothing finished yet today. Home → Projects lists older work.</p>
      : <ul className="recent-list">{done.map((item) => <li key={item.key}>
        <span><span className="badge muted">{item.kind}</span> {item.title}</span>
        <span className="small muted">{item.status} · {when(item.at)}</span>
        <button className="btn ghost sm" onClick={() => onOpen(item.open)}>Open</button>
      </li>)}</ul>}
  </section>
}

function taskStatus(item) {
  if (item.state === 'stopping') return 'Stopping…'
  if (item.waiting_for_gpu) return 'Waiting for GPU'
  if (item.state === 'running') return item.message || 'Running'
  if (item.kind === 'video') return 'Waiting'
  return item.position > 1 ? `Waiting · ${item.position - 1} ahead` : 'Next in queue'
}

export default function Activity({ data, enabled = [], jobs = [], onOpen, onDismissed, onChanged }) {
  if (!data) return <p className="muted">Loading…</p>
  const items = data.items || []
  return (
    <>
    <NeedsYou items={data.attention} onOpen={onOpen} onDismissed={onDismissed} />
    <section className="card activity">
      <h2>Activity</h2>
      <p className="muted">Video jobs and background tasks have separate queues. They can run together, but only one
        task can use the GPU at a time. You can leave this page.</p>
      <Hardware />
      <NotifyToggle />
      {items.length === 0 && <p>Nothing is running. {data.gpu_busy ? 'The GPU is busy with a quick task.' : ''}</p>}
      <ol className="activity-list">
        {items.map((item) => (
          <li key={`${item.kind}-${item.id}-${item.queued_at || ''}`} className={`activity-item ${item.state}`}>
            <div>
              <strong>{item.kind_label}</strong>{item.label ? ` · ${item.label}` : ''}
              <div className="small muted">
                {item.kind === 'video' ? 'Video queue' : 'Background queue'} · {taskStatus(item)}
              </div>
              <Estimate item={item} />
              {item.state === 'running' && item.progress != null &&
                <progress value={item.progress} max={1} style={{ width: '100%' }} />}
            </div>
            <span>
              {item.open && <button type="button" className="btn ghost sm" onClick={() => onOpen(item.open)}>Open</button>}
              {item.stoppable && item.state !== 'stopping' &&
                <StopButton kind={item.kind} id={item.id} running={item.state === 'running'} onStopped={onChanged} />}
            </span>
          </li>
        ))}
      </ol>
      {data.scheduled?.length > 0 && <>
        <h3>Planned</h3>
        <ol className="activity-list">
          {data.scheduled.map((item) => (
            <li key={`planned-${item.id}`} className="activity-item queued">
              <div>
                <strong>{item.op === 'final' ? 'Final version' : 'Story edit'}</strong> · {item.label}
                <div className="small muted">Starts {new Date(item.at * 1000).toLocaleString([], { weekday: 'short',
                  hour: '2-digit', minute: '2-digit' })}</div>
              </div>
              <span>
                <button type="button" className="btn ghost sm" onClick={() => onOpen({ screen: 'story', id: item.id })}>Open</button>
                <button type="button" className="btn ghost sm"
                  onClick={() => api.unscheduleStoryEdit(item.id).then(onChanged).catch(onChanged)}>Cancel</button>
              </span>
            </li>
          ))}
        </ol>
      </>}
    </section>
    <Finished enabled={enabled} jobs={jobs} onOpen={onOpen} />
    </>
  )
}
