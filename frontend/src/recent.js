import { localProjects } from './components/Recovery.jsx'
import { useEffect, useState } from 'react'
import { api } from './api.js'

/** Recent work across every part that is on, newest first. Merged here from what each part already saves:
 * nothing new is stored. Each item: { key, kind, title, at (ms), status, open } — open goes to App's openActivity. */
const ms = (t) => (t == null ? 0 : typeof t === 'number' ? (t < 1e12 ? t * 1000 : t) : Date.parse(t) || 0)

export function useProjects(enabled, jobs, revision = 0) {
  const [items, setItems] = useState({})
  const [errors, setErrors] = useState([])
  const [cadence, setCadence] = useState(null)
  const [voices, setVoices] = useState([])
  const on = enabled.join(',')
  useEffect(() => {
    const parts = on.split(',')
    let active = true
    setErrors([])
    const safe = (promise, key, map) => {
      const part = ['watch', 'daily', 'podcasts', 'medium'].includes(key) ? 'social' : key === 'revoice' ? 'voice' : 'create'
      promise.then(response => {
        if (!active) return
        if (key === 'watch') setCadence(response.cadence)
        const list = map(response).map(item => ({ ...item, part }))
        setItems(all => ({ ...all, [key]: list }))
      }).catch(() => { if (active) setErrors(old => [...old, key]) })
    }
    if (parts.includes('create')) {
      safe(api.stories(), 'stories', ({ items }) => (items || []).map((s) => ({ key: `story-${s.id}`, kind: 'Story',
        title: s.result?.title || (s.brief || '').slice(0, 60), thumb: api.storyFile(s.id, 'shot-1.png'), at: ms(s.finished || s.created), status: s.status,
        open: { screen: 'story', id: s.id } })))
      safe(api.explainers(), 'explainers', (r) => (r.items || r.explainers || []).map((e) => ({ key: `exp-${e.id}`,
        kind: 'Explainer', title: e.title || e.id, thumb: e.status === 'done' ? `/api/explainers/${e.id}/poster?v=${e.edits || 0}` : null, at: ms(e.finished || e.created), status: e.status,
        open: { screen: 'explainer', id: e.id } })))
      safe(api.scriptExports(), 'exports', r => r.items.map(e => ({ key: 'export-' + e.id, kind: 'Narrated short',
        title: e.title || e.id, at: ms(e.created), status: 'done', open: { screen: 'export', id: e.id, title: e.title, draft: e.draft_id } })))
      safe(api.scriptDrafts(), 'drafts', ({ items }) => (items || []).map((d) => ({ key: `draft-${d.id}`,
        kind: 'Script draft', title: d.title || 'Untitled draft', at: ms(d.updated || d.saved || d.created),
        status: 'draft', open: { screen: 'draft', id: d.id } })))
      safe(api.characters(), 'characters', (r) => {
        const members = Object.fromEntries((r.items || []).map((m) => [m.id, m]))
        const latest = {}
        for (const t of r.tasks || []) {
          const m = members[t.target]
          if (t.status === 'done' && m && !(latest[m.id]?.at > ms(t.finished || t.created))) {
            latest[m.id] = { key: `ch-${m.id}`, kind: 'Character', title: m.name, at: ms(t.finished || t.created),
              status: 'done', thumb: m.images?.[1] ? api.scriptImage(m.images[1]) : null,
              open: { screen: 'characters', id: m.id } }
          }
        }
        return Object.values(latest)
      })
    }
    if (parts.includes('voice')) {
      api.voices().then(r => { if (active) setVoices(r.voices || []) }).catch(() => {})
      safe(api.revoiceList(), 'revoice', ({ items }) => (items || []).map((r) => ({ key: `rv-${r.id}`,
        kind: 'Re-voice', title: r.name || r.title || r.id, at: Math.max(...[r.updated, r.convert_updated, r.pickup_updated, r.created].map(ms)),
        status: r.status || (r.output || r.convert_output || r.pickup_output ? 'done' : 'draft'),
        open: { screen: 'revoice', id: r.id } })))
    }
    if (parts.includes('social')) {
      safe(api.releaseWatch(), 'watch', r => posts(r, 'release-watch', 'Release Watch'))
      safe(api.dailyDose(), 'daily', r => posts(r, 'daily-dose', 'Daily Dose'))
      safe(api.mediumDrafts(), 'medium', r => r.drafts.map(d => ({ key: 'md-' + d.name, kind: 'Medium draft',
        title: d.title || d.name, at: ms(d.modified), status: 'draft', open: { screen: 'medium-drafts', id: d.name } })))
      safe(api.podcastEpisodes(), 'podcasts', r => r.episodes.map(e => ({ key: 'pod-' + e.show + '/' + e.id,
        kind: 'Podcast', title: [e.show_title, e.title || e.id].filter(Boolean).join(' · '), at: ms(e.updated || e.created),
        status: e.running ? 'running' : e.stages && e.done === e.stages ? 'done' : 'draft',
        open: { screen: 'teen-taal', show: e.show, id: e.id } })))
    }
    return () => { active = false }
  }, [on, revision])
  const clips = enabled.includes('clips') ? (jobs || []).flatMap(j => {
    const cover = j.clips?.find(c => c.cover)?.cover
    const video = { key: 'job-' + j.id, kind: 'Video project', part: 'clips', title: j.title || j.source,
      thumb: cover ? api.fileUrl(j.id, cover) : null, at: ms(j.updated_at || j.created_at), status: j.status,
      open: { screen: 'job', id: j.id } }
    const posts = (j.clips || []).filter(c => c.approved).flatMap(c => Object.entries(c.content || {})
      .filter(([, post]) => post).map(([platform, post]) => ({
        key: ['post', j.id, c.index, platform].join('-'), kind: platform + ' post', part: 'clips',
        title: post.title || c.title || video.title, status: post.status || 'draft', at: video.at,
        open: { screen: 'post', id: j.id, clip: c.index, platform },
      })))
    return [video, ...posts]
  }) : []
  const projects = [...clips, ...localProjects(), ...Object.values(items).flat()].filter(i => enabled.includes(i.part))
    .sort((a, b) => b.at - a.at)
  const overview = { voices, cadence, stories: items.stories || [], drafts: items.drafts || [],
    explainers: items.explainers || [], episodes: items.podcasts || [] }
  return { projects, errors, overview }
}

function posts(data, screen, kind) {
  const rows = new Map()
  for (const e of [...(data.history || []), ...(data.items || [])]) {
    const post = e.item || e
    if (!e.id || (!e.item && e.status && !e.title && !e.heading)) continue
    rows.set(e.id, { key: screen + '-' + e.id, kind, title: post.title || post.heading || e.id,
      at: ms(e.published_at || e.day || post.researched_at || post.released) || rows.get(e.id)?.at || 0,
      status: e.status === 'published' || !e.item ? 'posted' : e.status, open: { screen, id: e.id } })
  }
  return [...rows.values()]
}

export function useRecent(enabled, jobs, limit = 20) {
  return useProjects(enabled, jobs).projects.filter(item => item.at).slice(0, limit)
}

export const FINISHED = ['done', 'finished', 'complete', 'completed', 'failed', 'cancelled', 'stopped', 'posted']

export const when = (at) => new Date(at).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
