import { useEffect, useState } from 'react'
import { api } from '../api.js'

// Teen Taal: episodes → stories, letters, anecdotes and Medium drafts (docs/teen-taal.md). Local stages (download,
// transcription, slices…) run here in the background queue; the reading and writing stages run in Claude Code or
// Codex: copy the prompt, paste it there. The tracker reads the files, so work done in either place shows up here.
const STATE = { done: '✓ Done', skipped: '– Not needed', next: '→ Next', todo: 'To do' }

function seconds(stamp) {
  return String(stamp).split(':').reduce((t, x) => t * 60 + Number(x), 0)
}

function copy(text, setNote) {
  navigator.clipboard.writeText(text).then(() => setNote('Copied'), () => setNote('Copy failed: select and copy by hand'))
}

function Stages({ ep, onRun, busy }) {
  const [prompt, setPrompt] = useState(null)
  const [note, setNote] = useState('')
  const show = (stage) => api.teenTaalPrompt(ep.id, stage).then(setPrompt, (e) => setNote(e.message))
  const running = ep.run && ['queued', 'running'].includes(ep.run.state)
  return <div className="card">
    <table className="showcase-table"><tbody>
      {ep.stages.map((s) => <tr key={s.id}>
        <td className="small"><strong>{s.label}</strong>
          <div className="muted">{s.kind === 'agent' ? `Claude Code / Codex · ${s.model}` : s.gpu ? 'Here · GPU' : 'Here'}</div></td>
        <td className="small">{STATE[s.state]}</td>
        <td className="row-btns">
          {s.kind === 'local'
            ? <button className="btn sm ghost" disabled={busy || running} onClick={() => onRun(s.id)}>
              {s.state === 'done' ? 'Run again' : 'Run'}</button>
            : <button className="btn sm ghost" onClick={() => show(s.id)}>Copy prompt</button>}
        </td>
      </tr>)}
    </tbody></table>
    {ep.run && <div className="small">
      <strong>Last run here:</strong> {ep.run.stage} · {ep.run.state}{ep.run.error && <span className="warning"> — {ep.run.error}</span>}
      {ep.run.log?.length > 0 && <pre className="tt-log">{ep.run.log.slice(-12).join('\n')}</pre>}
    </div>}
    {prompt && <div className="form">
      <p className="small">Paste into Claude Code or Codex (model: <strong>{prompt.model}</strong>). It records its
        progress in claude/progress.md, so another agent can pick up where it stopped.</p>
      <textarea readOnly rows={10} value={prompt.text} />
      <div className="row-btns">
        <button className="btn" onClick={() => copy(prompt.text, setNote)}>Copy</button>
        <button className="btn ghost" onClick={() => setPrompt(null)}>Close</button>
        <span className="small muted">{note}</span>
      </div>
    </div>}
    {ep.progress.length > 0 && <details><summary className="small">Handoff log (progress.md)</summary>
      <pre className="tt-log">{ep.progress.join('\n')}</pre></details>}
  </div>
}

// What a reader sees first: the Medium story (Hindi | English); the faithful text and the editor's notes fold away.
function Reader({ ep, files, title }) {
  const pick = (name) => files.find((f) => f.endsWith('/' + name))
  const [texts, setTexts] = useState({})
  const [note, setNote] = useState('')
  const wanted = ['story.hi.md', 'story.en.md', 'source.hi.md', 'source.en.md', 'sources.md', 'additions.md',
    'review.md', 'notes.md'].map(pick).filter(Boolean)
  useEffect(() => {
    let live = true
    Promise.all(wanted.map((f) => api.teenTaalFile(ep.id, f).then((t) => [f, t], () => [f, ''])))
      .then((r) => live && setTexts(Object.fromEntries(r)))
    return () => { live = false }
  }, [ep.id, files.join()])
  const block = (f, label) => f && <div key={f} className="tt-text">
    <div className="tt-text-head"><strong>{label}</strong>
      <button className="btn sm ghost" onClick={() => copy(texts[f] || '', setNote)}>Copy</button></div>
    <div className="tt-body">{texts[f] ?? '…'}</div>
  </div>
  const pair = (hi, en, hiLabel, enLabel) => (pick(hi) || pick(en)) &&
    <div className="tt-pair">{block(pick(hi), hiLabel)}{block(pick(en), enLabel)}</div>
  const story = pair('story.hi.md', 'story.en.md', 'हिंदी', 'English')
  const source = pair('source.hi.md', 'source.en.md', 'मूल पाठ', 'Original, translated')
  const notes = ['additions.md', 'review.md', 'notes.md', 'sources.md'].map(pick).filter(Boolean)
  if (!wanted.length) return <p className="muted">Nothing written for {title} yet.</p>
  return <div>
    {story || <p className="muted">No Medium story for this one; here is what was said.</p>}
    {story ? source && <details className="tt-fold"><summary>What was said on the show (faithful text)</summary>
      {source}</details> : source}
    {notes.length > 0 && <details className="tt-fold"><summary>Editor's notes (what was added, review)</summary>
      {notes.map((f) => block(f, { 'additions.md': 'What the story adds', 'review.md': 'Review',
        'notes.md': 'Notes', 'sources.md': 'Where each part comes from' }[f.split('/').pop()]))}</details>}
    <span className="small muted">{note}</span>
  </div>
}

const BADGE = {
  story: ['Story', 'good', 'Has a Medium story in Hindi and English'],
  collection: ['In collection', 'info', ''],
  possible: ['Story possible', 'warn', 'Worth a story: not written yet (only 3-5 are written per episode)'],
  thin: ['Too short', 'muted', 'Too short or slight for a story of its own; its faithful text is kept'],
}

function Badge({ status }) {
  const [label, tone, tip] = BADGE[status?.kind] || BADGE.thin
  return <span className={`tt-badge ${tone}`} title={tip || `Part of ${status.host}'s collection`}>
    {status?.kind === 'collection' ? `In ${status.host}'s collection` : label}</span>
}

// The prompt to paste into Claude Code / Codex that writes stories for the chosen items (Opus, then Sonnet review)
function WritePrompt({ ep, ids, label }) {
  const [p, setP] = useState(null)
  const [note, setNote] = useState('')
  if (!ids.length) return null
  return <div className="tt-fold">
    <button className="btn sm ghost" onClick={() => api.teenTaalPrompt(ep.id, 'write', ids).then(setP,
      (e) => setNote(e.message))}>{label}</button>
    {p && <div className="form">
      <p className="small">Paste into Claude Code or Codex (model: <strong>{p.model}</strong>). Then run the review
        prompt (Sonnet) from ⚙ Workflow.</p>
      <textarea readOnly rows={8} value={p.text} />
      <div className="row-btns"><button className="btn" onClick={() => copy(p.text, setNote)}>Copy</button>
        <button className="btn ghost" onClick={() => setP(null)}>Close</button></div>
    </div>}
    <span className="small muted">{note}</span>
  </div>
}

function Item({ ep, item }) {
  const [open, setOpen] = useState(false)
  const [start, end] = [seconds(item.spans[0][0]), seconds(item.spans[item.spans.length - 1][1])]
  const heard = ep.listening[item.id]
  return <div className={`tt-item ${open ? 'open' : ''}`}>
    <button className="tt-item-head" onClick={() => setOpen(!open)}>
      <span className="tt-stars">{'★'.repeat(item.worth || 0)}</span>
      <span className="tt-title">{item.title_en}<span className="tt-hi">{item.title_hi}</span></span>
      <span className="tt-meta">{item.type === 'comment' ? 'comment · ' : ''}{item.writer || item.teller} · {item.spans[0][0]}
        <Badge status={item.status} /></span>
    </button>
    {open && <div className="tt-item-body">
      {item.gist_en && <p className="muted">{item.gist_en}</p>}
      {item.status.kind === 'possible' && <WritePrompt ep={ep} ids={[item.id]} label="Copy prompt to write this story" />}
      <Reader ep={ep} files={item.files} title={item.id} />
      <details className="tt-fold"><summary>Listen to this part of the episode</summary>
        <div className="row-btns">
          <audio controls preload="none" src={api.teenTaalAudio(ep.id, start, Math.min(end, start + 300))} />
          <label className="small"><input type="checkbox" defaultChecked={heard?.done}
            onChange={(e) => api.teenTaalListen(ep.id, item.id, e.target.checked, heard?.note || '')} /> Checked by
            ear</label>
        </div></details>
    </div>}
  </div>
}

// Reader names: tales (kissa, legend, joke) · the hosts' own lives · their ideas · listeners' letters (comments read
// on air are short letters, so they live here too) · each host's collection
const SECTIONS = [['story', 'Tales · क़िस्से', ['story']], ['anecdote', "From the hosts' lives · आपबीती", ['anecdote']],
  ['thought', "Hosts' ideas · विचार", ['thought']], ['letter', 'Letters · चिट्ठियाँ', ['letter', 'comment']],
  ['hosts', 'Host collections', []]]
const TYPES_OF = Object.fromEntries(SECTIONS.map(([k, , types]) => [k, types]))

function Workflow({ ep, onRun, busy }) {
  const notes = Object.entries(ep.texts).filter(([, t]) => t)
  return <div>
    <p className="muted">For making episodes. Local steps run here; the reading and writing steps run in Claude
      Code or Codex from the copied prompt.</p>
    <Stages ep={ep} onRun={onRun} busy={busy} />
    {notes.map(([name, t]) => <details key={name} className="tt-fold"><summary>{name}</summary>
      <div className="tt-body">{t}</div></details>)}
  </div>
}

function Episode({ id, onBack }) {
  const [ep, setEp] = useState(null)
  const [section, setSection] = useState('story')
  const [workflow, setWorkflow] = useState(false)
  const [onlyStories, setOnlyStories] = useState(false)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const load = () => api.teenTaalEpisode(id).then(setEp, (e) => setErr(e.message))
  useEffect(() => { load() }, [id])
  useEffect(() => {
    if (!ep?.run || !['queued', 'running'].includes(ep.run.state)) return
    const t = setTimeout(load, 3000)
    return () => clearTimeout(t)
  }, [ep])
  const run = (stage) => {
    setBusy(true)
    api.teenTaalRun(id, stage).then(load, (e) => setErr(e.message)).finally(() => setBusy(false))
  }
  if (!ep) return <div className="tt">{err ? <div className="banner error">{err}</div> : 'Loading…'}</div>
  const count = (s) => s === 'hosts' ? ep.collections.length : ep.items.filter((i) => TYPES_OF[s].includes(i.type)).length
  const inSection = ep.items.filter((i) => TYPES_OF[section]?.includes(i.type))
  const possible = inSection.filter((i) => i.status.kind === 'possible').map((i) => i.id)
  const items = inSection.filter((i) => !onlyStories || i.status.kind === 'story')
    .sort((a, b) => (b.worth || 0) - (a.worth || 0))
  return <div className="tt">
    <button className="btn ghost sm" onClick={onBack}>← All episodes</button>
    <div className="tt-ep-head">
      <h2>Episode {ep.number}</h2>
      <button className={`btn sm ${workflow ? '' : 'ghost'}`} onClick={() => setWorkflow(!workflow)}>
        {workflow ? 'Back to reading' : '⚙ Workflow'}</button>
    </div>
    <p className="muted">{ep.title} · <a href={ep.url} target="_blank" rel="noreferrer">Watch on YouTube</a></p>
    {err && <div className="banner error">{err}</div>}
    {workflow ? <Workflow ep={ep} onRun={run} busy={busy} /> : <>
      <div className="tt-tabs">
        {SECTIONS.filter(([t]) => count(t)).map(([t, label]) =>
          <button key={t} className={section === t ? 'on' : ''} onClick={() => setSection(t)}>
            {label} <span>{count(t)}</span></button>)}
      </div>
      {section === 'hosts' ? <>
        <p className="muted">Each host's short anecdotes, gathered into one piece.</p>
        {ep.collections.map((c) => <div key={c.kind + c.host} className="tt-item open">
          <div className="tt-item-head"><span className="tt-title">{c.host}
            <span className="tt-hi">{c.kind === 'anecdotes' ? 'short anecdotes' : 'thoughts'}</span></span></div>
          <div className="tt-item-body"><Reader ep={ep} files={c.files} title={c.host} /></div>
        </div>)}
      </> : <>
        <label className="small"><input type="checkbox" checked={onlyStories}
          onChange={(e) => setOnlyStories(e.target.checked)} /> Only the ones with a Medium story</label>
        <WritePrompt ep={ep} ids={possible} label={`Copy prompt to write all ${possible.length} possible stories here`} />
        {items.map((i) => <Item key={i.id} ep={ep} item={i} />)}
      </>}
    </>}
  </div>
}

// a drawn character for each host: original stand-ins designed from a description in Characters (never photos)
function HostCast() {
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { api.teenTaalHosts().then(setData, (e) => setErr(e.message)) }, [])
  if (!data || !data.hosts.length) return null
  const pick = (host, id) => api.teenTaalSetHosts({ ...data.cast, [host]: id })
    .then((r) => setData({ ...data, cast: r.cast }), (e) => setErr(e.message))
  return <details className="tt-fold"><summary>Host characters · {Object.keys(data.cast).length}/{data.hosts.length}</summary>
    <div className="form">
      <p className="small muted">A drawn character for each host, for posters and story pictures. Use original
        stand-ins made from a description in Create → Characters, not likenesses of the real hosts.</p>
      {err && <div className="banner error">{err}</div>}
      {data.hosts.map((host) => <label key={host}>{host} <select value={data.cast[host] || ''}
        onChange={(e) => pick(host, e.target.value)}>
        <option value="">no character yet</option>
        {data.characters.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>)}
    </div></details>
}

export default function TeenTaal({ openId = null }) {
  const [episodes, setEpisodes] = useState(null)
  const [open, setOpen] = useState(openId)
  const [url, setUrl] = useState('')
  const [number, setNumber] = useState('')
  const [q, setQ] = useState('')
  const [results, setResults] = useState(null)
  const [err, setErr] = useState('')
  const load = () => api.teenTaal().then((r) => setEpisodes(r.episodes), (e) => setErr(e.message))
  useEffect(() => { if (!open) load() }, [open])
  const add = (e) => {
    e.preventDefault()
    api.teenTaalNew(url.trim(), Number(number)).then((r) => { setUrl(''); setNumber(''); setOpen(r.id) },
      (x) => setErr(x.message))
  }
  const find = (e) => {
    e.preventDefault()
    api.teenTaalSearch(q).then((r) => setResults(r.results), (x) => setErr(x.message))
  }
  if (open) return <Episode id={open} onBack={() => setOpen(null)} />
  return <div className="tt">
    <h2>Teen Taal</h2>
    <p className="small muted">Each episode becomes complete stories, letters, anecdotes and host collections in Hindi
      and English, with Medium drafts. Downloading and transcription run here; the reading and writing run in Claude
      Code or Codex from the prompts on each episode's Stages tab. Aaj Tak owns the show: ask before republishing.</p>
    {err && <div className="banner error">{err}</div>}
    <HostCast />
    <details className="tt-fold"><summary>+ Add an episode</summary>
    <form className="form" onSubmit={add}>
      <div className="row-btns">
        <input placeholder="YouTube link" value={url} onChange={(e) => setUrl(e.target.value)} />
        <input placeholder="Episode no." type="number" min="1" value={number} onChange={(e) => setNumber(e.target.value)} />
        <button className="btn" disabled={!url || !number}>Add and prepare</button>
      </div>
    </form></details>
    <form className="row-btns" onSubmit={find}>
      <input placeholder="Search titles, tellers, writers (Hindi or English)" value={q} onChange={(e) => setQ(e.target.value)} />
      <button className="btn ghost" disabled={!q.trim()}>Search</button>
      {results && <button type="button" className="btn sm ghost" onClick={() => setResults(null)}>Clear</button>}
    </form>
    {results && <table className="showcase-table"><tbody>
      {results.map((r) => <tr key={r.id}>
        <td className="small">E{r.number}</td><td>{'★'.repeat(r.worth || 0)}</td>
        <td className="small">{r.title_en}<div className="muted">{r.title_hi}</div></td>
        <td className="small muted">{r.type} · {r.writer || r.teller}</td>
        <td><button className="btn sm ghost" onClick={() => setOpen(r.episode)}>Open episode</button></td>
      </tr>)}
      {!results.length && <tr><td className="small muted">Nothing found.</td></tr>}
    </tbody></table>}
    {episodes && !episodes.length && <p className="muted">No episodes yet. Paste an episode's YouTube link and its number above, then run the stages from the episode page.</p>}
    {episodes && <table className="showcase-table"><tbody>
      {episodes.map((e) => <tr key={e.id}>
        <td><img className="tt-thumb" alt="" loading="lazy" src={`/api/teen-taal/episodes/${e.id}/thumbnail`}
          onError={(ev) => { ev.target.style.visibility = 'hidden' }} /></td>
        <td><strong>E{e.number ?? '?'}</strong></td>
        <td className="small">{e.title}</td>
        <td className="small muted">{e.items} items · {e.drafts} drafts</td>
        <td className="small">{e.running ? 'Running…' : e.next ? `Next: ${e.next}` : `${e.done}/${e.stages} ✓`}</td>
        <td><button className="btn sm ghost" onClick={() => setOpen(e.id)}>Open</button></td>
      </tr>)}
    </tbody></table>}
  </div>
}
