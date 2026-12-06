import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { PLATFORMS } from '../util.js'

// Who you reach on each platform (backend audience.py). The "Where this fits" scores lift clips that talk about
// what that audience wants, and every post is written for them. A platform you don't post on gets no posts.
const HINTS = {
  youtube: ['students and early-career developers', 'quick, practical how-tos'],
  instagram: ['young professionals in India', 'relatable moments and one idea to save'],
  x: ['founders and tech people', 'sharp opinions, numbers, threads'],
  linkedin: ['hiring managers and team leads', 'career lessons they can share with their team'],
}

export default function Audiences() {
  const [saved, setSaved] = useState(null)
  const [edit, setEdit] = useState(null)
  const [state, setState] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    api.audiences().then((r) => { setSaved(r.platforms); setEdit(r.platforms) }).catch((e) => setError(e.message))
  }, [])
  if (!edit) return <div className="voice-wrap">{error ? <div className="banner error">{error}</div> : 'Loading…'}</div>

  const dirty = JSON.stringify(edit) !== JSON.stringify(saved)
  const icons = Object.fromEntries(PLATFORMS.map((p) => [p.key, p.icon]))
  const set = (key, patch) => {
    setEdit(edit.map((item) => (item.key === key ? { ...item, ...patch } : item)))
    setState('')
  }
  const save = async () => {
    setState('saving')
    setError('')
    try {
      const body = Object.fromEntries(edit.map(({ key, active, who, wants, notes }) => [key, { active, who, wants, notes }]))
      const r = await api.saveAudiences(body)
      setSaved(r.platforms)
      setEdit(r.platforms)
      setState('saved')
    } catch (e) {
      setError(e.message)
      setState('')
    }
  }
  return (
    <div className="voice-wrap audiences">
      <h2>Audiences</h2>
      <p className="muted">Who you talk to on each platform. ClipForge uses it twice: <b>Where this fits</b> scores a
        clip higher where it talks about what that audience wants, and every post is written for them (the facts still
        come only from the clip). Leave a platform empty to write for everyone; untick it if you don't post there.</p>
      {error && <div className="banner error">{error}</div>}
      {edit.map((item) => (
        <section key={item.key} className={`card form audience ${item.active ? '' : 'off'}`}>
          <label className="check"><input type="checkbox" checked={item.active}
            onChange={(e) => set(item.key, { active: e.target.checked })} />
            <b><span className="picon">{icons[item.key]}</span> {item.name}</b>
            {!item.active && <span className="muted small"> — no posts written for it</span>}</label>
          {item.active && <>
            <label>Who they are<input value={item.who} maxLength={300} placeholder={`e.g. ${HINTS[item.key]?.[0] || ''}`}
              onChange={(e) => set(item.key, { who: e.target.value })} /></label>
            <label>What they come for<input value={item.wants} maxLength={300}
              placeholder={`e.g. ${HINTS[item.key]?.[1] || ''}`} onChange={(e) => set(item.key, { wants: e.target.value })} /></label>
            <label>Notes (tone, language, what to avoid)<input value={item.notes} maxLength={300}
              placeholder="e.g. Hinglish is fine, no slang, no hashtags in the text"
              onChange={(e) => set(item.key, { notes: e.target.value })} /></label>
          </>}
        </section>
      ))}
      <div className="row-btns">
        <button className="btn primary" disabled={!dirty || state === 'saving'} onClick={save}>
          {state === 'saving' ? 'Saving…' : 'Save audiences'}</button>
        {state === 'saved' && <span className="muted">Saved. New posts and fit scores use it.</span>}
      </div>
    </div>
  )
}
