import { useEffect, useState } from 'react'
import { api } from './api.js'

/** Recent work across every part that is on, newest first. Merged here from what each part already saves:
 * nothing new is stored. Each item: { key, kind, title, at (ms), status, open } — open goes to App's openActivity. */
const ms = (t) => (t == null ? 0 : typeof t === 'number' ? (t < 1e12 ? t * 1000 : t) : Date.parse(t) || 0)

export function useRecent(enabled, jobs, limit = 20) {
  const [items, setItems] = useState({})
  const on = enabled.join(',')
  useEffect(() => {
    const parts = on.split(',')
    const put = (key, list) => setItems((all) => ({ ...all, [key]: list }))
    const safe = (p, key, map) => p.then((r) => put(key, map(r))).catch(() => {})
    if (parts.includes('create')) {
      safe(api.stories(), 'stories', ({ items }) => (items || []).map((s) => ({ key: `story-${s.id}`, kind: 'Story',
        title: s.result?.title || (s.brief || '').slice(0, 60), thumb: api.storyFile(s.id, 'shot-1.png'), at: ms(s.finished || s.created), status: s.status,
        open: { screen: 'story', id: s.id } })))
      safe(api.explainers(), 'explainers', (r) => (r.items || r.explainers || []).map((e) => ({ key: `exp-${e.id}`,
        kind: 'Explainer', title: e.title || e.id, thumb: e.status === 'done' ? `/api/explainers/${e.id}/poster?v=${e.edits || 0}` : null, at: ms(e.finished || e.created), status: e.status,
        open: { screen: 'explainer', id: e.id } })))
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
      safe(api.revoiceList(), 'revoice', ({ items }) => (items || []).map((r) => ({ key: `rv-${r.id}`,
        kind: 'Re-voice', title: r.name || r.title || r.id, at: ms(r.finished || r.created), status: r.status || 'done',
        open: { screen: 'revoice', id: r.id } })))
    }
    if (parts.includes('social')) {
      safe(api.releaseWatch(), 'watch', (r) => (r.history || []).map((h) => ({ key: `rw-${h.id}`,
        kind: 'Release Watch', title: h.title || h.id, at: ms(h.published_at), status: 'posted',
        thumb: `/api/release-watch/${encodeURIComponent(h.id)}/files/page_1.png`,
        open: { screen: 'release-watch', id: h.id } })))
      safe(api.teenTaal(), 'teentaal', ({ episodes }) => (episodes || []).map((e) => ({ key: `tt-${e.id}`,
        kind: 'Teen Taal', title: e.title || e.id, thumb: `/api/teen-taal/episodes/${e.id}/thumbnail`, at: ms(e.updated || e.created), status: e.status || '',
        open: { screen: 'teen-taal', id: e.id } })))
    }
  }, [on])
  const clips = on.split(',').includes('clips') ? (jobs || []).map((j) => ({ key: `job-${j.id}`, kind: 'Video project',
    title: j.title || j.source, thumb: (j.clips || []).find((c) => c.cover) ? api.fileUrl(j.id, j.clips.find((c) => c.cover).cover) : null, at: ms(j.updated_at || j.created_at), status: j.status, open: { screen: 'job', id: j.id } })) : []
  return [...clips, ...Object.values(items).flat()].filter((i) => i.at).sort((a, b) => b.at - a.at).slice(0, limit)
}

export const FINISHED = ['done', 'finished', 'complete', 'completed', 'failed', 'cancelled', 'stopped', 'posted']

export const when = (at) => new Date(at).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
