import { useEffect, useState } from 'react'
import { api } from '../api.js'

// "Ready to run?" (backend readiness.py): GPU, memory, disk, FFmpeg, Ollama + models, voices, images / motion /
// talking shots. Each check: ok | warn (runs, slower or with a fallback) | fail (cannot run) | off (optional).

const AREA_NAMES = { machine: 'This machine', video: 'Video jobs', voice: 'Voices', story: 'Stories and images' }
const MARK = { ok: '✓', warn: '!', fail: '✕', off: '–' }

export function useSystemCheck() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    setError('')
    api.systemCheck().then((result) => { if (alive) setData(result) }).catch(e => { if (alive) setError(e.message) })
    return () => { alive = false }
  }, [tick])
  return [data, () => setTick((n) => n + 1), error]
}

function Check({ item }) {
  return (
    <li className={`ready-check ${item.state}`}>
      <span className="ready-mark" aria-label={item.state}>{MARK[item.state]}</span>
      <div>
        <strong>{item.label}</strong> <span className="small muted">{item.detail}</span>
        {item.fix && <div className="small">What to do: {item.fix}</div>}
      </div>
    </li>
  )
}

// Problems that matter before starting long work of these areas (warn + fail only); nothing when all is well.
export function ReadyNotice({ areas }) {
  const [data] = useSystemCheck()
  const items = (data?.checks || []).filter((item) => areas.includes(item.area) && ['warn', 'fail'].includes(item.state))
  if (!items.length) return null
  return (
    <div className="banner ready-notice">
      <strong>Before you start</strong>
      <ul className="ready-list">{items.map((item) => <Check key={item.id} item={item} />)}</ul>
    </div>
  )
}

export default function Ready() {
  const [data, reload, error] = useSystemCheck()
  if (error) return <div role="alert" className="banner error">
    Could not check this machine. {error} <button className="btn ghost sm" onClick={reload}>Check again</button>
  </div>
  if (!data) return <p className="muted">Checking this machine…</p>
  const areas = Object.keys(AREA_NAMES)
  return (
    <section className="card ready">
      <div className="row-btns">
        <h2>Ready to run?</h2>
        <button type="button" className="btn ghost sm" onClick={reload}>Check again</button>
      </div>
      <p className={data.ready ? 'muted' : 'error'}>
        {data.ready
          ? (data.warn ? `Everything can run; ${data.warn} thing${data.warn > 1 ? 's' : ''} to look at below.`
            : 'Everything is ready.')
          : `${data.fail} thing${data.fail > 1 ? 's' : ''} cannot run until fixed (✕ below).`}
      </p>
      {areas.map((area) => {
        const items = data.checks.filter((item) => item.area === area)
        return items.length ? <div key={area}>
          <h3>{AREA_NAMES[area]}</h3>
          <ul className="ready-list">{items.map((item) => <Check key={item.id} item={item} />)}</ul>
        </div> : null
      })}
    </section>
  )
}
