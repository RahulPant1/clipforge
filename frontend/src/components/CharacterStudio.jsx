import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import ReportProblem from './ReportProblem.jsx'

// Character Studio: make animated design characters without making a story — from a description or from photos of a
// person who agreed (consent recorded), and a talking test clip per character.
const BUSY = ['queued', 'running']
const TASK_NAMES = {
  describe: 'Describing the photos', variants: 'Making three takes', choose: 'Building the character',
  from_description: 'Designing the character', test_clip: 'Making the talking test clip',
  expressions: 'Making expressions',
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

function NewFromDescription({ voices, start }) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [voice, setVoice] = useState('kokoro:af_heart')
  const [height, setHeight] = useState(1)
  const ready = name.trim() && description.trim().length >= 10
  return <div className="form">
    <label>Name<input value={name} maxLength={40} onChange={(event) => setName(event.target.value)} /></label>
    <label>What they look like
      <textarea rows={3} maxLength={350} value={description} placeholder="a small round green frog with big glossy eyes, a yellow raincoat and red boots"
        onChange={(event) => setDescription(event.target.value)} /></label>
    <div className="row-btns"><VoicePicker voices={voices} value={voice} onChange={setVoice} />
      <Height value={height} onChange={setHeight} /></div>
    <button className="btn primary" disabled={!ready}
      onClick={() => start(api.createCharacter({ name, description, voice, height }))}>Design the character (~1-2 min)</button>
  </div>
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

function Character({ member, presets, problem, start, busy, onDeleted, setError }) {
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
      {studio.test_clip && <video controls src={api.characterTestClipUrl(member.id, studio.test_asset)} className="test-clip" />}
      <Expressions member={member} presets={presets} problem={problem} start={start} busy={busy} />
    </>}
  </section>
}

export default function CharacterStudio() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [mode, setMode] = useState('describe')
  const [openId, setOpenId] = useState(null)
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
        <button className="btn ghost" aria-pressed={mode === 'photos'} onClick={() => setMode('photos')}>From photos of a person</button>
      </div>
      {mode === 'describe' ? <NewFromDescription voices={data.voices} start={start} />
        : <NewFromPhotos maxPhotos={data.max_photos} onCreated={load} setError={setError} />}
    </section>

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
    {open && <Character key={open.id} member={open} presets={data.expressions || []}
      problem={data.expressions_problem} start={start} busy={busyFor(open.id)}
      onDeleted={() => { setOpenId(null); load() }} setError={setError} />}
  </div>
}
