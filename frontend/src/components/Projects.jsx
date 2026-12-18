import { useState } from 'react'
import Icon from './Icon.jsx'
import { when } from '../recent.js'

export default function Projects({ enabled, projects, errors, info, refresh, onOpen }) {
  const [query, setQuery] = useState('')
  const [part, setPart] = useState('')
  const [status, setStatus] = useState('')
  const [limit, setLimit] = useState(20)
  const needle = query.trim().toLowerCase()
  const results = projects.filter(p => (!part || p.part === part) && (!status || p.status === status)
    && [p.title, p.kind, p.open.id, info[p.part].label].join(' ').toLowerCase().includes(needle))
  const change = setter => e => { setter(e.target.value); setLimit(20) }
  return <section className="card form project-list">
    <div className="row-btns project-title"><h3>Projects</h3><span className="small muted" role="status">{results.length} of {projects.length}</span>
      <button className="btn ghost sm" onClick={refresh}>Refresh</button></div>
    <div className="project-filters">
      <input type="search" aria-label="Search projects" placeholder="Search titles, types or IDs" value={query} onChange={change(setQuery)} />
      <select aria-label="Filter by part" value={part} onChange={change(setPart)}>
        <option value="">All parts</option>
        {enabled.map(id => <option key={id} value={id}>{info[id].label}</option>)}
      </select>
      <select aria-label="Filter by status" value={status} onChange={change(setStatus)}>
        <option value="">All statuses</option>
        {[...new Set([...projects.map(p => p.status), status])].filter(Boolean).sort().map(s => <option key={s}>{s}</option>)}
      </select>
    </div>
    {!!errors.length && <p className="warn small">Could not refresh {errors.join(', ')}. Some projects may be missing.</p>}
    {!results.length && <p className="muted">{projects.length ? 'No matching projects.' : 'Saved work will appear here.'}</p>}
    {(part || query || status) && <button className="btn ghost sm" onClick={() => { setPart(''); setStatus(''); setQuery('') }}>Clear filters</button>}
    <ul className="recent-list">{results.slice(0, limit).map(p => <li key={p.key}>
      <span className="recent-thumb"><Icon name={p.part} />{p.thumb && <img className="recent-thumb" alt="" loading="lazy" src={p.thumb}
        onError={e => { e.target.hidden = true }} />}</span>
      <span><strong>{p.title}</strong><br /><span className="small muted">{info[p.part].label} · {p.kind}</span></span>
      <span className="small muted">{p.status}{p.at ? ' · ' + when(p.at) : ''}</span>
      <button className="btn ghost sm" aria-label={'Open ' + p.title} onClick={() => onOpen(p.open)}>Open</button>
    </li>)}</ul>
    {results.length > limit && <button className="btn ghost" onClick={() => setLimit(limit + 20)}>Show more</button>}
  </section>
}
