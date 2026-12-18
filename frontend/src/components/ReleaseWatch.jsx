import OutputControls, { editSection } from './OutputControls.jsx'
import { useRecovery } from './Recovery.jsx'
import PosterDesign from './PosterDesign.jsx'
import { Fragment, useEffect, useState } from 'react'
import { api } from '../api.js'

// Release Watch: GPU Uncle's daily AI release one-pager (+ up to 3 detail pages). The research is done OUTSIDE the
// app by Claude Code (/release-watch) or Codex from approved official sources (docs/release-watch-research.md); each
// researched item lands in the inbox, is checked here (every number must be in a quote from an official page), drawn,
// reviewed and posted by you.
const STATUS = { queued: 'Not drawn yet', rendered: 'Ready to post', published: 'Posted', skipped: 'Skipped' }
const REACTION_LABELS = {
  excited: 'Excited', happy: 'Happy', shocked: 'Shocked', sly: 'Sly wink', suspicious: 'Suspicious',
  unimpressed: 'Unimpressed', confused: 'Confused', sleepy: 'Sleepy',
}

function Problems({ problems }) {
  if (!problems.length) return null
  return <ul className="small rw-problems">
    {problems.map((p, k) => <li key={k} className={p.level}><strong>{p.field || 'item'}</strong>: {p.message}</li>)}
  </ul>
}

const LANES = { llm: 'LLMs', agents: 'Agents', image_video: 'Image & video', voice_music: 'Voice & music',
  embedding_vision: 'Embeddings & vision', local_tools: 'Local AI tools', platform: 'Prices & platforms' }

function FactCheck({ rows }) {
  const facts = rows.filter((r) => r.evidence)
  const voice = rows.filter((r) => !r.evidence && r.shown)
  return <details className="rw-factcheck" open><summary>Check the facts ({facts.length})</summary>
    <p className="small muted">Every fact on the pages beside the official sentence it comes from. Open a link if
      anything looks off.</p>
    <table className="showcase-table rw-facts"><tbody>
      {facts.map((r, k) => <tr key={k}>
        <td className="small"><strong>{r.field}</strong><div>{r.shown}</div></td>
        <td className="small muted">“{r.evidence}”</td>
        <td className="small">{r.url && <a href={r.url} target="_blank" rel="noreferrer">{r.source || 'page'}</a>}</td>
      </tr>)}
    </tbody></table>
    <ul className="small">{voice.map((r, k) => <li key={k}><strong>{r.field}</strong>: {r.shown}</li>)}</ul>
  </details>
}

function daysAgo(seconds) {
  const days = Math.floor((Date.now() / 1000 - seconds) / 86400)
  return days <= 0 ? 'today' : days === 1 ? 'yesterday' : `${days} days ago`
}

function Cadence({ cadence }) {
  const tone = cadence.next === 'research' ? 'go' : 'wait'
  const label = { research: 'Ready for the next post', post_waiting: 'Post the waiting one first',
    done_today: 'Done for today' }[cadence.next]
  return <div className={`rw-cadence ${tone}`}>
    <strong>{label}.</strong> {cadence.message}
    {cadence.last && <> Last: <em>{cadence.last.title}</em> ({cadence.last.day}).</>}
    {cadence.backlog > 0 && <> {cadence.backlog} more in the backlog.</>}
  </div>
}

function Backlog({ candidates, onChanged }) {
  const [error, setError] = useState('')
  const [openId, setOpenId] = useState(null)
  const [copiedId, setCopiedId] = useState(null)
  const drop = (cid) => api.setReleaseWatchCandidate(cid, 'dropped').then(onChanged).catch((e) => setError(e.message))
  return <details className="card" open={candidates.length > 0}><summary>Backlog · {candidates.length}</summary>
    <p className="small muted">Choose <strong>Prepare draft</strong> for a one-line command to run in Claude Code
      (or Codex). When the draft is ready, refresh Release Watch and open it in the Inbox.</p>
    {candidates.length === 0 && <p className="muted small">Empty.</p>}
    <table className="showcase-table"><tbody>
      {candidates.map((c) => <Fragment key={c.cid}><tr>
        <td><strong>{c.title}</strong> <span className="small muted rw-row-meta">score {c.score} · {LANES[c.lane] || c.lane} ·
          {' '}{c.maker} · released {c.released}</span>
          <div className="small">{c.pitch}</div></td>
        <td className="small"><a href={c.url} target="_blank" rel="noreferrer">official page</a></td>
        <td><div className="row-btns">
          <button className="btn sm ghost" aria-expanded={openId === c.cid}
            aria-label={`${openId === c.cid ? 'Close' : 'Prepare draft for'} ${c.title}`}
            onClick={() => setOpenId(openId === c.cid ? null : c.cid)}>
            {openId === c.cid ? 'Close' : 'Prepare draft'}
          </button>
          <button className="btn sm ghost" onClick={() => drop(c.cid)}>Drop</button>
        </div></td>
      </tr>
      {openId === c.cid && <tr><td colSpan={3}>
        <section className="form" aria-label={`${c.title} backlog details`}>
          <h3>{c.title}</h3>
          <p>{c.pitch}</p>
          <p>Run this in Claude Code (or ask Codex the same). The agent reads the official page, writes the Inbox item
            with a quote for every fact, and shows it to you for approval. A model name or a maker works too:
            <code>/release-watch {c.title}</code>.</p>
          <label>Command<input readOnly value={draftCommand(c)} onFocus={(e) => e.target.select()} /></label>
          <div className="row-btns">
            <button className="btn sm" onClick={async () => {
              setError('')
              try {
                await navigator.clipboard.writeText(draftCommand(c))
                setCopiedId(c.cid)
              } catch {
                setError('Could not copy. Select the command and copy it manually.')
              }
            }}>{copiedId === c.cid ? 'Copied' : 'Copy command'}</button>
            <a className="btn sm ghost" href={c.url} target="_blank" rel="noreferrer">
            Open official source
          </a></div>
        </section>
      </td></tr>}
      </Fragment>)}
    </tbody></table>
    {error && <div className="banner error">{error}</div>}
  </details>
}

// Claude Code: the skill takes a backlog id (or a model name / maker) and goes straight to the draft
function draftCommand(candidate) {
  return `/release-watch ${candidate.cid}`
}

function History({ history }) {
  return <details className="card"><summary>Posted · {history.length}</summary>
    <p className="small muted">Everything you marked posted. The agent and the checker never repeat these, even after
      an inbox file is deleted.</p>
    {history.length === 0 && <p className="muted small">Nothing posted yet. Run <code>/release-watch</code> in Claude Code to research today's post.</p>}
    <table className="showcase-table"><tbody>
      {history.map((r) => <tr key={r.id} id={'posted-' + r.id}>
        <td className="small">{r.episode ? `EP. ${String(r.episode).padStart(3, '0')}` : ''}</td>
        <td><strong>{r.title}</strong> <span className="small muted">{r.maker} · {r.kind}</span>
          <div className="small muted">{r.headline}</div></td>
        <td className="small">{daysAgo(r.published_at)}{r.url && <> · <a href={r.url} target="_blank" rel="noreferrer">post</a></>}</td>
      </tr>)}
    </tbody></table>
  </details>
}

function SeriesSettings({ series, hosts, onSaved }) {
  const [draft, setDraft] = useState(series)
  const [error, setError] = useState('')
  useEffect(() => setDraft(series), [series])
  const save = () => api.saveReleaseWatchSeries(draft).then(onSaved).then(() => setError('')).catch((e) => setError(e.message))
  const field = (key, label) => <label>{label}
    <input value={draft[key] || ''} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} /></label>
  return <details className="card"><summary>Series settings</summary>
    <div className="form">
      {field('name', 'Series name')}
      <label>Host <select value={draft.host || ''} onChange={(e) => setDraft({ ...draft, host: e.target.value })}>
        {hosts.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select></label>
      <div><span className="muted small">Sidekicks (up to 2 regulars who talk it over on an extra last page, when the
        research writes an exchange)</span>
        <div className="row-btns">{hosts.filter((h) => h.id !== draft.host).map((h) => {
          const on = (draft.sidekicks || []).includes(h.id)
          return <button key={h.id} type="button" className="btn ghost sm" aria-pressed={on} onClick={() => {
            const now = on ? (draft.sidekicks || []).filter((k) => k !== h.id) : [...(draft.sidekicks || []), h.id].slice(0, 2)
            setDraft({ ...draft, sidekicks: now })
          }}>{h.name}</button>
        })}</div></div>
      {field('signature', 'Signature line (footer, right)')}
      {field('gpu_test', 'Name of the GPU box')}
      {field('tagline', 'Footer line')}
      <div className="row-btns"><button className="btn" onClick={save}>Save</button></div>
      {error && <div className="banner error">{error}</div>}
    </div>
  </details>
}

const countWords = (text) => (String(text || '').match(/[\w'’]+/g) || []).length

function MediumArticle({ entry }) {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState(null)
  const [answers, setAnswers] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState('')
  useEffect(() => {
    if (!open) return
    api.releaseWatchMedium(entry.id).then((d) => { setData(d); setAnswers(d.answers) }).catch((e) => setError(e.message))
  }, [open, entry.id])
  const flash = (what) => { setCopied(what); setTimeout(() => setCopied(''), 1500) }
  const save = () => {
    setBusy(true); setError('')
    return api.saveReleaseWatchMedium(entry.id, { ...answers, try_first: answers.try })
      .then((d) => { setData(d); setAnswers(d.answers); return d })
      .catch((e) => { setError(e.message); return null }).finally(() => setBusy(false))
  }
  const copyArticle = async () => {
    const d = await save()
    if (!d || !d.ready) return
    try {
      await navigator.clipboard.write([new ClipboardItem({
        'text/html': new Blob([d.html], { type: 'text/html' }),
        'text/plain': new Blob([d.markdown], { type: 'text/plain' }) })])
    } catch { await navigator.clipboard.writeText(d.markdown) }
    flash('article')
  }
  const copyText = (text, what) => navigator.clipboard.writeText(text).then(() => flash(what))
  const set = (key) => (e) => setAnswers({ ...answers, [key]: e.target.value })
  const text = (key, label, rows = 3) => <label>{label}
    <span className="small muted">{data.prompts[key]}</span>
    <textarea rows={rows} value={answers[key] || ''} onChange={set(key)} /></label>
  const w = data?.words
  const takeWords = countWords(answers?.take)
  return <details className="rw-medium" onToggle={(e) => setOpen(e.target.open)}>
    <summary>Medium article (you write the take)</summary>
    {!data && !error && <p className="small muted">Loading…</p>}
    {data && answers && <div className="form">
      <p className="small muted">Medium holds back stories that are mostly AI-written. Here the facts are the makers' own
        quotes (already checked), the AI help is disclosed in the first paragraph and the picture gets an AI-image
        caption. The title and your take are yours: the app only asks questions.</p>
      <label>Title<span className="small muted">{data.prompts.title}</span>
        <input value={answers.title} placeholder={entry.item.headline} onChange={set('title')} /></label>
      <label>Subtitle<span className="small muted">{data.prompts.subtitle}</span>
        <input value={answers.subtitle} onChange={set('subtitle')} /></label>
      {text('take', `My take · ${takeWords} / ${data.min_take}+ words`, 9)}
      {text('run', 'Can you run it at home? (under the GPU line)')}
      {text('doubts', "What I'm not sure about")}
      {text('try', "What I'd try first")}
      {w && <p className="small">Your words: <strong>{w.yours}</strong> · app headings and labels: {w.app} · quoted
        from the makers: {w.quoted} · <strong>{Math.round(w.share * 100)}%</strong> of the unquoted text is yours</p>}
      {data.missing.length > 0 && <div className="banner">Still needed: {data.missing.join('; ')}</div>}
      {data.warnings.length > 0 && <ul className="rw-problems">{data.warnings.map((m) => <li key={m} className="warning">{m}</li>)}</ul>}
      <div className="row-btns">
        <button className="btn ghost" disabled={busy} onClick={save}>{busy ? 'Saving…' : 'Save'}</button>
        <button className="btn" disabled={busy} onClick={copyArticle}
          title="Saves first; copies only when the title and your take are there">
          {copied === 'article' ? 'Copied' : 'Copy for Medium'}</button>
        <a className="btn ghost" href={api.releaseWatchMediumFile(entry.id)}>Download .md</a>
        {data.image && <a className="btn ghost" href={api.releaseWatchFile(entry.id, data.image, entry.version)} download>
          Download the picture</a>}
        {data.image && <button className="btn ghost" onClick={() => copyText(data.image_caption, 'caption')}>
          {copied === 'caption' ? 'Copied' : 'Copy picture caption'}</button>}
      </div>
      <p className="small muted">Paste into a new Medium story, then add the picture above its caption (Medium can't
        take pictures from this app) and keep the first-paragraph note. Tags (Medium takes 5): {data.tags.join(', ')}.
        Use the paywall only for writing that is yours: Medium keeps AI-written stories out of it.</p>
      <label>Link to the Medium story<input value={answers.url} placeholder="https://medium.com/…" onChange={set('url')} /></label>
    </div>}
    {error && <div className="banner error">{error}</div>}
  </details>
}

const POSE_LABELS = { pointing: 'Pointing', thumbs_up: 'Thumbs up', arms_crossed: 'Arms crossed', shrug: 'Shrug',
  thinking: 'Thinking', holding_card: 'Holding a card', waving: 'Waving', facepalm: 'Facepalm', celebrating: 'Celebrating',
  relaxed: 'Hands in pockets' }

function ItemEditor({ entry, reactions, props, poses = [], hosts = [], onChanged }) {
  const item = entry.item
  const initial = () => ({ headline: item.headline, quote: item.quote, why: item.why, hype: item.hype_check?.text, hook: item.caption?.hook,
    body: item.caption?.body })
  const [words, setWords] = useState(initial)
  const recovery = useRecovery('release/' + entry.id, initial(), setWords)
  const [url, setUrl] = useState(entry.url || '')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  useEffect(() => { setWords(initial()); setUrl(entry.url || '') }, [entry]) // eslint-disable-line react-hooks/exhaustive-deps
  const run = (what, patch) => {
    setBusy(what); setError('')
    return api.editReleaseWatch(entry.id, patch).then(onChanged).catch((e) => setError(e.message)).finally(() => setBusy(''))
  }
  const field = (key, label, rows = 2) => <label>{label}
    <textarea rows={rows} value={words[key] || ''} onChange={e => {
      const next = { ...words, [key]: e.target.value }
      setWords(next); recovery.backup(next)
    }} /></label>
  const copy = () => navigator.clipboard.writeText(entry.caption).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) })
  const reaction = item.reaction || ''
  const drawn = entry.files.length > 0
  const designStale = JSON.stringify(entry.design || null) !== JSON.stringify(entry.rendered_design || null)
  return <div className="form">
    <FactCheck rows={entry.review || []} />
    {entry.status !== 'published' && <details open={!drawn}>
      <summary>Character, expression and pose</summary>
      <div className="row-btns">
        <label className="inline">Character <select value={item.poster_host || ''} disabled={!!busy}
          onChange={(e) => run('face', { poster_host: e.target.value })}>
          <option value="">Series default</option>
          {hosts.map((host) => <option key={host.id} value={host.id}>{host.name}</option>)}
        </select></label>
      <label className="inline">Face <select value={reaction} disabled={!!busy}
        onChange={(e) => run('face', { reaction: e.target.value })}>
        {!reaction && <option value="">Default for this kind</option>}
        {reactions.map((r) => <option key={r} value={r}>{REACTION_LABELS[r] || r}</option>)}</select></label>
      <label className="inline">Holds <select value={item.prop || ''} disabled={!!busy}
        onChange={(e) => run('prop', { prop: e.target.value })}>
        <option value="">Nothing</option>
        {Object.entries(props).map(([name, char]) => <option key={name} value={name}>{char} {name}</option>)}</select></label>
      <label className="inline" title="Auto chooses saved poses by page. A manual pose applies to the whole post.">Pose
        <select value={item.pose || ''} disabled={!!busy} onChange={(e) => run('face', { pose: e.target.value })}>
          <option value="">Auto by page</option>
          <option value="none">Standing (the design)</option>
          {poses.map((p) => <option key={p} value={p}>{POSE_LABELS[p] || p}</option>)}</select></label>
      {busy === 'face' && <span className="small muted">Updating the character…</span>}
      </div>
    </details>}
    <PosterDesign key={entry.id} series="release-watch" entry={entry} disabled={!!busy} onChanged={() => onChanged(entry)} />
    {drawn && <>
    <div className="showcase-slides">
      {entry.files.map((name) => <a key={name} href={api.releaseWatchFile(entry.id, name, entry.version)} target="_blank" rel="noreferrer">
        <img src={api.releaseWatchFile(entry.id, name, entry.version)} alt={name} loading="lazy" /></a>)}
    </div>
    <div className="row-btns">
      <OutputControls src={api.releaseWatchZip(entry.id)} pages={entry.files.map(name => api.releaseWatchFile(entry.id, name, entry.version))}
          edit={entry.status !== 'published' ? () => editSection('release-edit-' + entry.id) : undefined}
          disabled={designStale} label="Download pages + caption" />
      <button className="btn ghost" onClick={copy}>{copied ? 'Copied' : 'Copy caption'}</button>
    </div>
    <label>Caption<textarea rows={10} readOnly value={entry.caption} /></label>
    </>}
    <MediumArticle entry={entry} />
    <details id={'release-edit-' + entry.id} open={!!recovery.notice}><summary>Edit the words</summary>
      {recovery.notice}
      <p className="small muted">The same checks run again: a number must still appear in an official quote.</p>
      {field('headline', 'Headline')}
      {field('quote', "GPU Uncle's line (speech bubble)")}
      {field('why', 'Why should you care?')}
      {field('hype', 'Hype check')}
      {field('hook', 'Caption first line')}
      {field('body', 'Caption body', 4)}
      <button className="btn" disabled={!!busy} onClick={() => run('words', words)}>
        {busy === 'words' ? 'Redrawing…' : 'Save and redraw'}</button>
    </details>
    <details><summary>Sources ({item.sources.length})</summary>
      <ul className="small">{item.sources.map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a></li>)}</ul>
    </details>
    {drawn && <div className="row-btns">
      <input value={url} placeholder="Link to the Instagram post" onChange={(e) => setUrl(e.target.value)} />
      <button className="btn ghost" disabled={!!busy || designStale} onClick={() => run('post', { url, status: 'published' })}>Mark posted</button>
      {entry.status === 'published' && <button className="btn ghost" disabled={!!busy}
        onClick={() => run('post', { status: 'rendered', url: '' })}>Not posted after all</button>}
    </div>}
    {error && <div className="banner error">{error}</div>}
  </div>
}

function Weekly() {
  const [items, setItems] = useState(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const load = () => api.releaseWatchWeekly().then(({ items: found }) => setItems(found)).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  if (!items) return null
  const act = async (id, promise) => {
    setBusy(id); setError('')
    try { await promise } catch (e) { setError(e.message) }
    setBusy(''); load()
  }
  return <details className="card" open={items.some((item) => item.status !== 'published')}>
    <summary>Weekly hype meter · {items.length}</summary>
    <p className="small muted">"What N newsletters said this week": made by Claude Code from your newsletter label
      (/newsletter-week). Every claim marked backed has the maker's own page and quote; the hype share is counted, not
      guessed. No newsletter text is used.</p>
    {error && <div className="banner error">{error}</div>}
    {items.length === 0 && <p className="muted">None yet. Run /newsletter-week in Claude Code once a week.</p>}
    {items.map((entry) => <div key={entry.id} className="form">
      <div className="row-btns"><strong>{entry.item?.headline || entry.id}</strong>
        <span className="muted">{entry.id.slice(5)} · {entry.status}{entry.ok ? ` · ${entry.inflation}% not backed` : ''}</span></div>
      {!entry.ok && <div className="banner error">{entry.problems.join(' · ')}</div>}
      {entry.files.length > 0 && <img className="rw-page" alt="" src={api.weeklyFile(entry.id, entry.files[0], entry.version)} />}
      {entry.caption && <textarea readOnly rows={6} value={entry.caption} />}
      <div className="row-btns">
        <button className="btn primary" disabled={!entry.ok || !!busy}
          onClick={() => act(entry.id, api.drawWeekly(entry.id))}>{busy === entry.id ? 'Drawing…' : entry.files.length ? 'Draw again' : 'Draw'}</button>
        {entry.files.length > 0 && <a className="btn ghost" download href={api.weeklyFile(entry.id, entry.files[0], entry.version)}>Download page</a>}
        {entry.status === 'rendered' && <button className="btn ghost" onClick={() => act(entry.id, api.setWeeklyStatus(entry.id, 'published'))}>Mark posted</button>}
      </div>
    </div>)}
  </details>
}

export default function ReleaseWatch({ openId: initial = null }) {
  const [data, setData] = useState(null)
  const [openId, setOpenId] = useState(initial)
  const [drawing, setDrawing] = useState(null)
  const [error, setError] = useState('')
  const load = () => api.releaseWatch().then(setData).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])
  useEffect(() => {
    if (!data || !openId) return
    const node = document.getElementById('release-editor') || document.getElementById('posted-' + openId)
    if (!node) return
    const group = node.closest('details')
    if (group) group.open = true
    node.scrollIntoView({ block: 'start' })
  }, [openId, !!data])
  if (!data) return <div className="form"><h2>Release Watch</h2>{error && <div className="banner error">{error}</div>}</div>
  const draw = (id) => {
    setDrawing(id); setError('')
    api.drawReleaseWatch(id).then((entry) => { setOpenId(entry.id); return load() })
      .catch((e) => setError(e.message)).finally(() => setDrawing(null))
  }
  const setStatus = (id, status) => api.editReleaseWatch(id, { status }).then(load).catch((e) => setError(e.message))
  const open = data.items.find((e) => e.id === openId)
  const host = data.hosts.find((h) => h.id === data.series.host)
  const changed = (entry) => { setOpenId(entry.id); return load() }
  return <div className="form showcase release-watch">
    <h2>Release Watch</h2>
    <Cadence cadence={data.cadence} />
    <p className="muted">{host ? host.name : 'Your host'} reacts to one AI release a day: a one-pager plus up to three
      detail pages and a caption. Every fact on the page is a quote from the maker's own blog, docs or model card.</p>
    <section className="card">
      <details><summary>How to research a release</summary>
      <p className="small">ClipForge does not go online for this. Research it with an agent, then press Reload. The
        agent first checks the rhythm above (one post a day at most, ideally every 1-3 days), then shows you a
        shortlist and asks which release to post, then shows you every fact beside its official quote for your OK:</p>
      <ul className="small">
        <li><strong>Claude Code</strong>: open this project and type <code>/release-watch</code></li>
        <li><strong>Codex</strong>: ask it to "do the Release Watch research" (it follows AGENTS.md)</li>
      </ul>
      <p className="small muted">The agent follows docs/release-watch-research.md, uses only the approved sources in
        backend/app/social/release_sources.json and saves one file into {data.inbox}.</p>
      </details>
      <div className="row-btns"><button className="btn ghost" onClick={load}>Refresh Release Watch</button></div>
      {error && <div className="banner error">{error}</div>}
    </section>
    {open && open.item && <section id="release-editor" className="card">
      <div className="row-btns"><h3>{open.item.title}</h3><span className="muted">{open.episode ? `EP. ${String(open.episode).padStart(3, '0')} · ` : ''}{STATUS[open.status]}</span>
        <button className="btn sm ghost" onClick={() => setOpenId(null)}>Close</button></div>
      <ItemEditor entry={open} reactions={data.reactions} props={data.props} poses={data.poses} hosts={data.hosts} onChanged={changed} />
    </section>}
    <details className="card" open><summary>Inbox · {data.items.length}</summary>
      {data.items.some((e) => e.ok && e.status !== 'published') && <p className="small muted">Drawing uses the local GPU. If it is busy, try again after the active job finishes.</p>}
      {data.items.length === 0 && <p className="muted small">Nothing researched yet.</p>}
      <table className="showcase-table"><tbody>
        {data.items.map((e) => <tr key={e.id}>
          <td><strong>{e.item?.title || e.id}</strong>
            <div className="small muted">{e.item?.maker} · {e.item?.kind} · released {e.item?.released} · by {e.item?.researched_by}</div>
            <Problems problems={e.problems} /></td>
          <td className="small">{e.ok ? STATUS[e.status] : 'Needs fixing'}
            {e.url && <> · <a href={e.url} target="_blank" rel="noreferrer">post</a></>}</td>
          <td className="row-btns">
            {e.item && <button className="btn sm ghost" onClick={() => setOpenId(e.id)}>
              {e.files.length ? 'Open' : 'Check facts'}</button>}
            {e.ok && e.status !== 'published' && <button className="btn sm ghost" disabled={!!drawing} onClick={() => draw(e.id)}>
              {drawing === e.id ? 'Drawing…' : e.files.length ? 'Draw again' : 'Draw pages'}</button>}
            {e.status !== 'published' && e.status !== 'skipped' && <button className="btn sm ghost"
              onClick={() => setStatus(e.id, 'skipped')}>Skip</button>}
            {e.status === 'skipped' && <button className="btn sm ghost"
              onClick={() => setStatus(e.id, e.files.length ? 'rendered' : 'queued')}>Bring back</button>}
          </td>
        </tr>)}
      </tbody></table>
    </details>
    <Backlog candidates={data.candidates} onChanged={load} />
    <Weekly />
    <History history={data.history} />
    <SeriesSettings series={data.series} hosts={data.hosts} onSaved={load} />
  </div>
}
