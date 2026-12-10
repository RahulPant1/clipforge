import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import ReportProblem from './ReportProblem.jsx'

// Character Studio: make animated design characters without making a story — from a description or from photos of a
// person who agreed (consent recorded), and a talking test clip per character.
const BUSY = ['queued', 'running']
const TASK_NAMES = {
  describe: 'Describing the photos', variants: 'Making three takes', choose: 'Building the character',
  from_description: 'Designing the character', test_clip: 'Making the talking test clip',
  expressions: 'Making expressions', poses: 'Drawing poses', cast_ideas: 'Suggesting characters',
  cast: 'Drawing the cast', takes: 'Making three designs', choose_take: 'Building the character',
}
const PHOTO_SET = [
  ['Front face, eyes to the camera, glasses as usually worn', 'Required (1)', 'Face and features'],
  ['Full body standing, front, arms relaxed, the outfit to keep', 'Strongly recommended', 'Body, build, outfit, shoes'],
  ['Three-quarter face (turned ~30°)', 'Recommended (1-2)', 'Face shape when the head turns'],
  ['Full body from the side or back', 'Optional', 'Hair from behind, outfit back'],
]

function VoicePicker({ voices, value, onChange }) {
  return <select value={value} onChange={(event) => onChange(event.target.value)}>
    {voices.map((voice) => <option key={voice.id} value={voice.id}>{voice.name}</option>)}
  </select>
}

function Height({ value, onChange }) {
  return <label>Height {value.toFixed(2)} <span className="muted">(1 = a grown-up)</span>
    <input type="range" min="0.3" max="1.3" step="0.05" value={value}
      onChange={(event) => onChange(Number(event.target.value))} /></label>
}

// Words added to the description: the design style itself is fixed (one look for every design character)
const LOOKS = ['cute and round', 'tall and slim', 'small child', 'grown-up', 'elderly', 'animal', 'robot']

const STYLE_LABELS = { animated3d: '3D animated', flat2d: 'Flat 2D', clay: 'Clay', comic: 'Comic ink', anime: 'Anime',
  pixel: 'Pixel art', papercut: 'Paper cut-out' }

// "Make a variation": the description form pre-filled, the words changed for the kind (same style and palette)
const VARIATIONS = {
  same: { label: 'Similar', name: (n) => `${n} 2`, words: (d) => d },
  family: { label: 'Family member', name: (n) => `${n}'s cousin`,
    words: (d) => `a family member of this character, same skin tone and colour palette, different age, hair and clothes: ${d}` },
  younger: { label: 'Younger', name: (n) => `Little ${n}`, height: 0.7,
    words: (d) => `the same character as a small child, same face shape, colours and signature item, child-size clothes: ${d}` },
  older: { label: 'Older', name: (n) => `Old ${n}`,
    words: (d) => `the same character as an elderly person, grey hair, a few wrinkles, same colours and signature item: ${d}` },
  rival: { label: 'Rival', name: (n) => `Anti-${n}`,
    words: (d) => `a rival of this character: similar build, opposite colour scheme, sharper angular clothes, smug look: ${d}` },
}
const variation = (member, kind) => {
  const v = VARIATIONS[kind] || VARIATIONS.same
  return { from: member.name, name: v.name(member.name).slice(0, 40), description: v.words(member.description).slice(0, 350),
    voice: member.voice, height: v.height || member.height, style: member.style, kind }
}

// "Make a cast": a theme → the story model suggests 2-6 different characters → you edit → three designs each
function MakeCast({ voices, start, tasks }) {
  const [theme, setTheme] = useState('')
  const [count, setCount] = useState(4)
  const [hindi, setHindi] = useState(false)
  const [style, setStyle] = useState('animated3d')
  const [people, setPeople] = useState(null)
  const [asked, setAsked] = useState(null)
  const idea = tasks.find((task) => task.kind === 'cast_ideas')
  useEffect(() => {  // the newest suggestion task that finished after this form asked
    if (asked && idea && idea.id === asked && idea.status === 'done' && Array.isArray(idea.result)) {
      setPeople(idea.result); setAsked(null)
    }
  }, [asked, idea])
  const set = (k, key, value) => setPeople((all) => all.map((p, i) => i === k ? { ...p, [key]: value } : p))
  const ask = () => start(api.castIdeas({ theme, count, hindi }).then((task) => setAsked(task.id)))
  const waiting = asked && idea?.id === asked && idea.status !== 'failed'
  return <div className="form">
    <p className="muted">One theme, several different characters that belong together (a boss, an intern, a granny, a
      pet…). You can change every name and look before anything is drawn; each then gets three designs to pick from
      (about 3–5 min a character, one after another in the background).</p>
    <label>Theme<input value={theme} maxLength={120} placeholder="Indian office comedy · school kids · AI lab"
      onChange={(e) => setTheme(e.target.value)} /></label>
    <div className="row-btns"><span className="small muted">How many:</span>
      {[2, 3, 4, 5, 6].map((n) => <button key={n} type="button" className="btn ghost sm" aria-pressed={count === n}
        onClick={() => setCount(n)}>{n}</button>)}
      <label className="small"><input type="checkbox" checked={hindi} onChange={(e) => setHindi(e.target.checked)} /> Hindi voices</label></div>
    <div className="row-btns" aria-label="Style"><span className="small muted">Style:</span>
      {Object.entries(STYLE_LABELS).map(([key, label]) => <button key={key} type="button" className="btn ghost sm"
        aria-pressed={style === key} onClick={() => setStyle(key)}>{label}</button>)}</div>
    <div className="row-btns"><button className="btn" disabled={theme.trim().length < 3 || waiting} onClick={ask}>
      {waiting ? 'Suggesting…' : people ? 'Suggest again' : 'Suggest characters'}</button></div>
    {people && <>
      {people.map((p, k) => <div key={k} className="card form">
        <div className="row-btns"><label>Name<input value={p.name} maxLength={40} onChange={(e) => set(k, 'name', e.target.value)} /></label>
          <span className="muted small">{p.role}{p.personality ? ` · ${p.personality}` : ''}</span>
          <button className="btn ghost sm" onClick={() => setPeople(people.filter((_, i) => i !== k))}>Leave out</button></div>
        <label>Look<textarea rows={2} maxLength={350} value={p.description} onChange={(e) => set(k, 'description', e.target.value)} /></label>
        <label>Voice <select value={p.voice} onChange={(e) => set(k, 'voice', e.target.value)}>
          {voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
      </div>)}
      <div className="row-btns"><button className="btn" disabled={!people.length || people.some((p) => !p.name.trim() || p.description.trim().length < 10)}
        onClick={() => start(api.makeCast({ people, style }).then(() => setPeople(null)))}>
        Draw {people.length} character{people.length === 1 ? '' : 's'} (three designs each)</button></div>
    </>}
  </div>
}

function NewFromDescription({ voices, start, seed, matches }) {
  const [name, setName] = useState(seed?.name || '')
  const [description, setDescription] = useState(seed?.description || '')
  const [outfit, setOutfit] = useState('')
  const [looks, setLooks] = useState([])
  const [voice, setVoice] = useState(seed?.voice || 'kokoro:af_heart')
  const [height, setHeight] = useState(seed?.height || 1)
  const [style, setStyle] = useState(seed?.style && STYLE_LABELS[seed.style] ? seed.style : 'animated3d')
  const full = [looks.join(', '), description.trim(), outfit.trim() && `wearing ${outfit.trim()}`]
    .filter(Boolean).join(', ').slice(0, 350)
  const ready = name.trim() && description.trim().length >= 10
  const toggle = (look) => setLooks((all) => all.includes(look) ? all.filter((x) => x !== look) : [...all, look])
  return <div className="form">
    {seed && <p className="muted">A variation of {seed.from}{seed.kind && seed.kind !== 'same' ? ` (${VARIATIONS[seed.kind].label.toLowerCase()})` : ''}:
      change the words, then make new designs. The style stays the same so they look like they belong together.</p>}
    <label>Name<input value={name} maxLength={40} onChange={(event) => setName(event.target.value)} /></label>
    <div className="row-btns" aria-label="Style"><span className="small muted">Style:</span>
      {Object.entries(STYLE_LABELS).map(([key, label]) => <button key={key} type="button" className="btn ghost sm"
        aria-pressed={style === key} onClick={() => setStyle(key)}>{label}</button>)}</div>
    <div className="row-btns">{LOOKS.map((look) => <button key={look} type="button" className="btn ghost sm"
      aria-pressed={looks.includes(look)} onClick={() => toggle(look)}>{look}</button>)}</div>
    <label>What they look like (face, hair, body)
      <textarea rows={3} maxLength={300} value={description} placeholder="a small round green frog with big glossy eyes"
        onChange={(event) => setDescription(event.target.value)} /></label>
    <label>Outfit and colours <span className="muted">(optional)</span>
      <input value={outfit} maxLength={120} placeholder="a yellow raincoat and red boots"
        onChange={(event) => setOutfit(event.target.value)} /></label>
    {matches.length > 0 && <div className="small muted">Your characters, to keep the same feel:
      <div className="row-btns">{matches.slice(0, 6).map((member) => <img key={member.id} className="match-thumb"
        title={member.name} alt={member.name} src={api.scriptImage(member.images[1] || member.images[0])} />)}</div></div>}
    <div className="row-btns"><VoicePicker voices={voices} value={voice} onChange={setVoice} />
      <Height value={height} onChange={setHeight} /></div>
    <p className="small muted">Sent as: {full || '…'}</p>
    <div className="row-btns">
      <button className="btn primary" disabled={!ready}
        onClick={() => start(api.characterTakes({ name, description: full, voice, height, style }))}>Make 3 designs to pick from (~3-5 min)</button>
      <button className="btn ghost" disabled={!ready}
        onClick={() => start(api.createCharacter({ name, description: full, voice, height, style }))}>Just one (~1-2 min)</button>
    </div>
  </div>
}

function Takes({ record, start, busy }) {
  return <section className="card form">
    <div className="row-btns"><h3>{record.replace ? `Pick ${record.name}'s new outfit` : `Pick a design for ${record.name}`}</h3>
      <button className="btn ghost sm" disabled={busy} onClick={() => start(api.dropCharacterTakes(record.key))}>Discard all</button></div>
    <p className="muted">{record.description}</p>
    <div className="row-btns sheet-row">{record.takes.map((take, i) => <figure key={take.id}>
      <img src={api.scriptImage(take.id)} alt={`Design ${i + 1}`} />
      <button className="btn primary sm" disabled={busy}
        onClick={() => start(api.chooseCharacterTake(record.key, i))}>Use this one</button>
    </figure>)}</div>
  </section>
}

function Outfit({ member, start, busy }) {
  const [outfit, setOutfit] = useState('')
  return <details><summary>New outfit</summary><div className="form">
    <p className="small muted">Same face, new clothes: three takes to pick from (~2 min). Picking one replaces the
      design; stories that use {member.name} keep working.</p>
    <input value={outfit} maxLength={120} placeholder="a green hoodie, jeans and white trainers"
      onChange={(event) => setOutfit(event.target.value)} />
    <button className="btn" disabled={busy || outfit.trim().length < 3}
      onClick={() => start(api.characterOutfit(member.id, outfit))}>Make 3 outfit takes</button>
  </div></details>
}

function Edit({ member, voices, onSaved, setError }) {
  const [name, setName] = useState(member.name)
  const [voice, setVoice] = useState(member.voice || 'kokoro:af_heart')
  const [height, setHeight] = useState(member.height || 1)
  return <details><summary>Edit name, voice, height</summary><div className="form">
    <label>Name<input value={name} maxLength={40} onChange={(event) => setName(event.target.value)} /></label>
    <div className="row-btns"><VoicePicker voices={voices} value={voice} onChange={setVoice} />
      <Height value={height} onChange={setHeight} /></div>
    <button className="btn" disabled={!name.trim()} onClick={() => api.editCharacter(member.id, { name, voice, height })
      .then(onSaved).catch((error) => setError(error.message))}>Save (no redraw)</button>
  </div></details>
}

function NewFromPhotos({ maxPhotos, onCreated, setError }) {
  const [name, setName] = useState('')
  const [files, setFiles] = useState([])
  const [consent, setConsent] = useState(false)
  const [sending, setSending] = useState(false)
  const submit = async () => {
    setSending(true)
    try {
      onCreated(await api.createPerson(name, consent, files))
      setName(''); setFiles([]); setConsent(false)
    } catch (error) { setError(error.message) }
    setSending(false)
  }
  return <div className="form">
    <table className="photo-set"><thead><tr><th>Photo</th><th>Needed?</th><th>Gives the character</th></tr></thead>
      <tbody>{PHOTO_SET.map(([photo, need, feeds]) => <tr key={photo}><td>{photo}</td><td>{need}</td><td>{feeds}</td></tr>)}</tbody>
    </table>
    <p className="muted">One person per photo, plain background, even daylight, sharp, nothing held in the hands, no
      sunglasses or hats unless part of the look. Expect “clearly that person as an animated character”, not a lookalike.</p>
    <label>Name<input value={name} maxLength={40} onChange={(event) => setName(event.target.value)} /></label>
    <label>Photos (1-{maxPhotos})<input type="file" accept="image/*" multiple
      onChange={(event) => setFiles([...event.target.files].slice(0, maxPhotos))} /></label>
    <label className="check"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
      {' '}This person agreed to an animated character made from their photos (children: a guardian agreed). Photos and
      the character stay on this computer; deleting the person deletes everything made from them.</label>
    <button className="btn primary" disabled={!name.trim() || !files.length || !consent || sending} onClick={submit}>
      {sending ? 'Checking photos…' : 'Add person'}</button>
  </div>
}

function Person({ person, voices, start, busy, onDeleted, setError }) {
  const [description, setDescription] = useState(person.description || '')
  const [pick, setPick] = useState(null)
  const [name, setName] = useState(person.name)
  const [voice, setVoice] = useState('kokoro:af_heart')
  const [height, setHeight] = useState(1)
  useEffect(() => setDescription(person.description || ''), [person.description])
  const saveDescription = () => api.editPersonDescription(person.id, description).catch((error) => setError(error.message))
  return <section className="card form">
    <div className="row-btns"><h3>{person.name}</h3>
      <button className="btn sm ghost" disabled={busy} onClick={async () => {
        if (!confirm(`Delete ${person.name}'s photos, takes and character?`)) return
        await api.deletePerson(person.id).catch((error) => setError(error.message)); onDeleted()
      }}>Delete person</button></div>
    <div className="row-btns">{person.photos.map((photo) => <figure key={photo.file} className="person-photo">
      <img src={api.personPhoto(person.id, photo.file)} alt="" />
      <figcaption>{photo.usable ? photo.kind : 'not usable'}{photo.warnings.map((warning) =>
        <span key={warning} className="warn"> · {warning}</span>)}</figcaption>
    </figure>)}</div>
    {person.character ? <p>Built as <strong>{person.character}</strong> — find it under Your characters.</p> : <>
      <label>Description (edit before making takes)
        <textarea rows={3} maxLength={350} value={description} onChange={(event) => setDescription(event.target.value)}
          onBlur={saveDescription} /></label>
      {person.holding && <p className="warn small">They hold {person.holding} in a photo: it can come along into the
        takes. A photo with empty hands works better.</p>}
      <div className="row-btns">
        <button className="btn" disabled={busy} onClick={() => start(api.describePerson(person.id))}>Describe from the photos</button>
        <button className="btn primary" disabled={busy || description.trim().length < 10}
          onClick={async () => { await saveDescription(); start(api.personVariants(person.id)) }}>Make three takes (~1 min)</button>
      </div>
      {person.variants?.length > 0 && <>
        <p className="muted">Closer to the photo ↔ cuter. Pick the one that is clearly them.</p>
        <div className="row-btns">{person.variants.map((variant, index) => <button key={variant.id}
          className={`card variant ${pick === index ? 'on' : ''}`} onClick={() => setPick(index)}>
          <img src={api.scriptImage(variant.id)} alt="" /><span>{variant.label}</span>
          {variant.likeness && <Likeness value={variant.likeness} />}</button>)}</div>
        {pick !== null && <div className="row-btns">
          <label>Character name<input value={name} maxLength={40} onChange={(event) => setName(event.target.value)} /></label>
          <VoicePicker voices={voices} value={voice} onChange={setVoice} />
          <Height value={height} onChange={setHeight} />
          <button className="btn primary" disabled={busy}
            onClick={() => start(api.choosePersonVariant(person.id, { variant: pick, name, voice, height }))}>Use this take</button>
        </div>}
      </>}
    </>}
  </section>
}

// How much of the photo a take keeps (characters.likeness): face look + colour distances. Measures for comparing the
// three takes, not a verdict: a take can be them with a lower number (the cute style changes the face).
const COLOUR_NAMES = { skin: 'skin', hair: 'hair', top: 'top' }
function Likeness({ value }) {
  const off = Object.entries(value.colours || {}).filter(([, delta]) => delta > 30).map(([part]) => COLOUR_NAMES[part])
  return <small className="muted likeness" title={`Face look ${value.look ?? '–'} · colour differences ${
    Object.entries(value.colours || {}).map(([part, delta]) => `${part} ${delta}`).join(', ') || '–'}`}>
    {value.look != null && <>face {Math.round(value.look * 100)}%</>}
    {off.length > 0 ? <> · {off.join(', ')} differ</> : <> · colours match</>}
  </small>
}

const STRENGTHS = [[0.7, 'Gentle'], [1, 'Normal'], [1.3, 'Strong']]

// Expressions of the portrait: LivePortrait moves the portrait's own pixels, so the design never changes.
function Poses({ member, choices, problem, start, busy }) {
  const made = member.studio?.poses || {}
  const any = Object.keys(made).length > 0
  if (!choices?.length) return null
  if (problem) return <p className="muted">Poses: {problem}</p>
  return <div className="expressions">
    <div className="row-btns">
      <h4>Poses</h4>
      <button className="btn" disabled={busy} onClick={() => start(api.characterPoses(member.id, []))}>
        {any ? 'Redo all' : 'Make all poses'} (~3 min)</button>
    </div>
    <p className="muted">Whole-body poses for posters and Release Watch. Small details (goggles, logos) can drift a
      little: Redo makes a new take of one pose.</p>
    <div className="expression-grid">{choices.map((pose) => {
      const done = made[pose.name]
      return <figure key={pose.name} className="expression pose">
        {done ? <a href={api.characterPoseUrl(member.id, pose.name, done.made)} download={`${member.id}-${pose.name}.png`}
          title="Download (transparent PNG)"><img src={api.characterPoseUrl(member.id, pose.name, done.made)} alt={pose.label} /></a>
          : <span className="story-blank" />}
        <figcaption>{pose.label}{' '}<button className="btn sm ghost" disabled={busy}
          onClick={() => start(api.characterPoses(member.id, [pose.name]))}>{done ? 'Redo' : 'Make'}</button></figcaption>
      </figure>
    })}</div>
  </div>
}

function Expressions({ member, presets, problem, start, busy }) {
  const [strength, setStrength] = useState(1)
  const made = member.studio?.expressions || {}
  const any = Object.keys(made).length > 0
  const old = any && member.studio.expressions_portrait && member.studio.expressions_portrait !== member.images[1]
  if (problem) return <p className="muted">Expressions: {problem}</p>
  return <div className="expressions">
    <div className="row-btns">
      <h4>Expressions</h4>
      <select value={strength} disabled={busy} aria-label="Strength"
        onChange={(event) => setStrength(Number(event.target.value))}>
        {STRENGTHS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
      <button className="btn" disabled={busy} onClick={() => start(api.characterExpressions(member.id, [], strength))}>
        {any ? 'Make all again' : 'Make expressions'} (~10 s)</button>
    </div>
    <p className="muted">The portrait's own face is moved, never redrawn, so the character stays exactly the same.
      {' '}Sad and cross only change a little.</p>
    {old && <p className="warn">Made from an older portrait: make them again.</p>}
    <div className="expression-grid">{presets.map((preset) => {
      const done = made[preset.name]
      return <figure key={preset.name} className="expression">
        {done ? <a href={api.characterExpressionUrl(member.id, preset.name, done.made)}
          download={`${member.id}-${preset.name}.png`} title="Download">
          <img src={api.characterExpressionUrl(member.id, preset.name, done.made)} alt={preset.label} /></a>
          : <span className="story-blank" />}
        <figcaption>{preset.label}{preset.subtle && <span className="muted"> · subtle</span>}
          {done && done.strength !== 1 && <span className="muted"> · {done.strength}×</span>}
          {' '}<button className="btn sm ghost" disabled={busy}
            onClick={() => start(api.characterExpressions(member.id, [preset.name], strength))}>
            {done ? 'Redo' : 'Make'}</button></figcaption>
      </figure>
    })}</div>
  </div>
}

function Character({ member, voices, usedIn, poseChoices, poseProblem, presets, problem, start, busy, onDeleted, onVary, onSaved, setError }) {
  const [line, setLine] = useState('')
  const studio = member.studio || {}
  const designed = member.design && member.images.length >= 2
  return <section className="card form character-detail">
    <div className="row-btns"><h3>{member.name}</h3>
      {!member.starter && <button className="btn sm ghost" disabled={busy} onClick={async () => {
        if (!confirm(`Delete ${member.name}?`)) return
        await api.deleteCharacter(member.id).catch((error) => setError(error.message)); onDeleted()
      }}>Delete</button>}</div>
    <p className="muted">{member.description}</p>
    <p className="small">Used in: {usedIn.length ? usedIn.join(' · ') : <span className="muted">nothing yet</span>}</p>
    <div className="row-btns">
      {!member.starter && <Edit member={member} voices={voices} onSaved={onSaved} setError={setError} />}
      <span className="small muted">Make a variation:</span>
      {Object.entries(VARIATIONS).map(([kind, v]) => <button key={kind} className="btn ghost sm"
        onClick={() => onVary(kind)}>{v.label}</button>)}
      {designed && !member.starter && <Outfit member={member} start={start} busy={busy} />}
    </div>
    {!designed ? <p className="muted">Drawn from text in every shot (not a design character): no sheet or test clip.</p> : <>
      <div className="row-btns sheet-row">
        <figure><img src={api.scriptImage(member.images[2] || member.images[0])} alt="" /><figcaption>Design sheet</figcaption></figure>
        <figure><img src={api.scriptImage(member.images[1])} alt="" /><figcaption>Portrait</figcaption></figure>
      </div>
      <div className="row-btns">
        <input value={line} maxLength={160} placeholder={`Hi! I'm ${member.name}. It's so nice to finally meet you!`}
          onChange={(event) => setLine(event.target.value)} />
        <button className="btn" disabled={busy} onClick={() => start(api.characterTestClip(member.id, line))}>
          Talking test clip (~5 min)</button>
      </div>
      {busy && studio.pending_still && <figure className="pending-still">
        <img src={api.scriptImage(studio.pending_still)} alt="" />
        <figcaption>The close-up the test clip starts from. The talking part takes about 5 minutes
          {studio.pending_since ? ` (started ${Math.max(0, Math.round((Date.now() / 1000 - studio.pending_since) / 60))} min ago)` : ''}.</figcaption>
      </figure>}
      {studio.test_clip && <video controls src={api.characterTestClipUrl(member.id, studio.test_asset)} className="test-clip" />}
      <Expressions member={member} presets={presets} problem={problem} start={start} busy={busy} />
      <Poses member={member} choices={poseChoices} problem={poseProblem} start={start} busy={busy} />
    </>}
  </section>
}

export default function CharacterStudio({ openId: initial = null }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [mode, setMode] = useState('describe')
  const [openId, setOpenId] = useState(initial)
  const [vary, setVary] = useState(null)
  const [usage, setUsage] = useState({ stories: [], host: null })
  useEffect(() => {
    api.stories().then(({ items }) => setUsage((u) => ({ ...u, stories: items || [] }))).catch(() => {})
    api.releaseWatch().then((r) => setUsage((u) => ({ ...u, host: r.series?.host }))).catch(() => {})
    api.scriptDrafts().then(({ items }) => setUsage((u) => ({ ...u, drafts: items || [] }))).catch(() => {})
  }, [])
  const timer = useRef(null)
  const load = useCallback(() => api.characters().then(setData).catch((e) => setError(e.message)), [])
  useEffect(() => { load() }, [load])
  const running = (data?.tasks || []).filter((task) => BUSY.includes(task.status))
  useEffect(() => {
    clearTimeout(timer.current)
    if (running.length) timer.current = setTimeout(load, 2000)
    return () => clearTimeout(timer.current)
  }, [data, load, running.length])
  const start = async (promise) => {
    setError('')
    try { await promise } catch (e) { setError(e.message) }
    load()
  }
  if (!data) return <p className="muted">{error || 'Loading characters…'}</p>
  const busyFor = (target) => running.some((task) => task.target === target)
  // tasks are newest first: a failure that a later run of the same step fixed is not shown
  const failed = data.tasks.filter((task, k) => task.status === 'failed' && !data.tasks.slice(0, k).some((later) =>
    later.kind === task.kind && later.target === task.target && later.status === 'done')).slice(0, 3)
  const people = data.people.filter((person) => !person.character)
  const open = data.items.find((member) => member.id === openId)
  const usedIn = (id) => [...(usage.host === id ? ['Release Watch host'] : []),
    ...usage.stories.filter((story) => (story.cast || []).includes(id))
      .map((story) => `Story: ${story.result?.title || (story.brief || '').slice(0, 40)}`),
    ...(usage.drafts || []).filter((draft) => (draft.storyboard || []).some((scene) => (scene.shot?.cast || []).includes(id)))
      .map((draft) => `Narrated short: ${draft.title || 'untitled draft'}`)]
  const designs = data.items.filter((member) => member.design && member.images?.length >= 2)
  return <div className="character-studio form">
    <h2>Characters</h2>
    <p className="muted">Animated characters you can reuse in Stories, series and Content Studio scenes. Every design
      character is drawn once and reused pixel for pixel, so far and near shots stay the same character.</p>
    {error && <div className="banner error">{error}</div>}
    {running.map((task) => <div key={task.id} className="banner">{TASK_NAMES[task.kind]} for {task.target}…</div>)}
    {failed.map((task) => <div key={task.id} className="banner error">{TASK_NAMES[task.kind]} for {task.target} failed: {task.error}
      {' '}<ReportProblem kind="character" id={task.target} /></div>)}

    <section className="card form">
      <h3>Create a character</h3>
      <div className="row-btns">
        <button className="btn ghost" aria-pressed={mode === 'describe'} onClick={() => setMode('describe')}>From a description</button>
        <button className="btn ghost" aria-pressed={mode === 'cast'} onClick={() => setMode('cast')}>Make a cast from a theme</button>
        <button className="btn ghost" aria-pressed={mode === 'photos'} onClick={() => setMode('photos')}>From photos of a person</button>
      </div>
      {mode === 'cast' ? <MakeCast voices={data.voices} start={start} tasks={data.tasks} /> : mode === 'describe' ? <NewFromDescription key={vary ? `${vary.from}-${vary.kind}` : 'new'} voices={data.voices} start={start} seed={vary} matches={designs} />
        : <NewFromPhotos maxPhotos={data.max_photos} onCreated={load} setError={setError} />}
    </section>

    {(data.takes || []).map((record) => <Takes key={record.key} record={record} start={start} busy={busyFor(record.key)} />)}

    {people.map((person) => <Person key={person.id} person={person} voices={data.voices} start={start}
      busy={busyFor(person.id)} onDeleted={load} setError={setError} />)}

    <section className="card">
      <h3>Your characters · {data.items.length}</h3>
      <div className="cast-grid">{data.items.map((member) => <button key={member.id}
        className={`card cast-tile ${openId === member.id ? 'on' : ''}`} onClick={() => setOpenId(member.id)}>
        {member.images?.[1] || member.images?.[0]
          ? <img src={api.scriptImage(member.images[1] || member.images[0])} alt="" /> : <span className="story-blank" />}
        <span>{member.name}{member.design ? '' : ' · text only'}</span>
      </button>)}</div>
    </section>
    {open && <Character key={open.id} member={open} voices={data.voices} poseChoices={data.poses} poseProblem={data.poses_problem} usedIn={usedIn(open.id)} onSaved={load}
      onVary={(kind) => { setMode('describe'); setVary(variation(open, kind)); window.scrollTo(0, 0) }} presets={data.expressions || []}
      problem={data.expressions_problem} start={start} busy={busyFor(open.id)}
      onDeleted={() => { setOpenId(null); load() }} setError={setError} />}
  </div>
}
