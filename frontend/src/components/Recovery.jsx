import { useEffect, useState } from 'react'

const prefix = 'clipforge.backup.v1:'

function read(key) {
  try {
    const item = JSON.parse(localStorage.getItem(prefix + key))
    if (item?.at && item.value != null) return item
  } catch { /* storage may be disabled */ }
  return null
}

// A local copy is never submitted to the server on mount. A restore only fills the editor.
export function useRecovery(key, saved, restore) {
  const [copy, setCopy] = useState(() => key && read(key))
  const [error, setError] = useState(false)
  const [editing, setEditing] = useState(false)
  const baseline = JSON.stringify(saved)
  useEffect(() => {
    setCopy(key && read(key))
    setEditing(false)
    setError(false)
  }, [key])
  function discard() {
    try {
      localStorage.removeItem(prefix + key)
      setCopy(null)
      setError(false)
    } catch { setError(true) }
  }
  function backup(value) {
    if (!key) return
    if (JSON.stringify(value) === baseline) return discard()
    const item = { at: Date.now(), value }
    try {
      localStorage.setItem(prefix + key, JSON.stringify(item))
      setCopy(item)
      setEditing(true)
      setError(false)
    } catch { setError(true) }
  }
  useEffect(() => {
    if (!key || saved == null) return
    const stored = read(key)
    if (stored && JSON.stringify(stored.value) === baseline) discard()
  }, [key, baseline])
  const notice = error ? <span role="alert" className="warn small">Browser backup unavailable. Save before leaving.</span>
    : copy && <span className="row-btns small muted recovery">
      {editing ? 'Backed up in this browser' : 'Browser draft · ' + new Date(copy.at).toLocaleString()}
      {!editing && <button type="button" className="btn sm" onClick={() => { restore(copy.value); setEditing(true) }}>Restore</button>}
      <button type="button" className="btn ghost sm" onClick={discard}>Discard backup</button>
    </span>
  return { backup, discard, notice }
}

export function localProjects() {
  return [['idea', 'Video idea'], ['story', 'Story brief'], ['explainer', 'Explainer'], ['script/new', 'Narrated short']].flatMap(([screen, kind]) => {
    const entry = read(screen)
    if (!entry) return []
    const value = entry.value
    return [{ key: 'local-' + screen, part: 'create', kind, status: 'browser draft', at: entry.at,
      title: String(value.title || value.topic || value.text || value.brief || value).slice(0, 90), open: { screen: 'local', id: screen } }]
  })
}
