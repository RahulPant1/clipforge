import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Compute a rate only across observations of the same running task and stage.
export function estimates(items, samples, now) {
  const active = new Set()
  const result = items.map(item => {
    const key = JSON.stringify([item.kind, item.id, item.started_at, item.stage])
    const p = item.progress
    if (item.waiting_for_gpu || item.state !== 'running' || !Number.isFinite(p) || p < 0 || p >= 1) return item
    active.add(key)
    const sample = samples.get(key)
    if (!sample || p < sample.last || now - sample.changed > 90000) {
      samples.set(key, { start: now, changed: now, from: p, last: p })
      return item
    }
    if (p > sample.last) { sample.changed = now; sample.last = p }
    if (sample.changed - sample.start < 4000 || p - sample.from < 0.01) return item
    const remaining = (sample.changed - sample.start) * (1 - p) / (p - sample.from) - (now - sample.changed)
    return remaining > 0 ? { ...item, eta: Math.ceil(remaining / 1000) } : item
  })
  for (const key of samples.keys()) if (!active.has(key)) samples.delete(key)
  return result
}

export function Estimate({ item }) {
  if (item.state !== 'running' || item.waiting_for_gpu || !Number.isFinite(item.progress)) return null
  const seconds = item.eta
  return <div className="small muted">{Math.round(item.progress * 100)}% · {seconds
    ? `About ${seconds < 60 ? seconds + 's' : Math.ceil(seconds / 60) + ' min'} left${item.kind === 'video' ? ' in this stage' : ''}`
    : 'Estimating time…'}</div>
}

export default function Hardware() {
  const [gpu, setGpu] = useState()
  useEffect(() => {
    let alive = true, timer
    async function refresh() {
      const value = await api.gpu().then(r => r.gpu).catch(() => null)
      if (!alive) return
      setGpu(value)
      timer = setTimeout(refresh, 5000)
    }
    refresh()
    return () => { alive = false; clearTimeout(timer) }
  }, [])
  if (!gpu) return <p className="small muted">{gpu === undefined ? 'Checking GPU…' : 'GPU metrics unavailable on this machine.'}</p>
  return <div className="card form">
    <strong>{gpu.name}</strong>
    <label>VRAM · {gpu.used_gb.toFixed(1)} / {gpu.total_gb.toFixed(1)} GiB
      <progress value={gpu.used_gb} max={gpu.total_gb} /></label>
    <label>GPU utilization · {gpu.utilization == null ? 'Unavailable' : gpu.utilization + '%'}
      {gpu.utilization != null && <progress value={gpu.utilization} max={100} />}</label>
  </div>
}
