import { useEffect, useState } from 'react'
import { api } from '../api.js'

export default function PosterDesign({ series, entry, disabled, onChanged }) {
  const [data, setData] = useState(null)
  const [layout, setLayout] = useState(entry.design?.layout || 'classic')
  const [palette, setPalette] = useState(entry.design?.palette || 'auto')
  const [pages, setPages] = useState([])
  const [comparison, setComparison] = useState([])
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const stale = JSON.stringify(entry.design || null) !== JSON.stringify(entry.rendered_design || null)

  const item = entry.item
  useEffect(() => {
    setPages([])
    setComparison([])
  }, [item?.poster_host, item?.reaction, item?.prop, item?.pose])

  async function run(action) {
    setBusy(true)
    setMessage('')
    try {
      if (action === 'load') setData(await api.posterDesign(series, entry.id))
      if (action === 'preview') {
        setComparison([])
        setPages([])
        setPages((await api.posterDesign(series, entry.id, action, layout, palette)).pages)
      }
      if (action === 'compare') {
        setPages([])
        setComparison([])
        const chosen = data.choices.find(option => option.id === layout)
        const candidates = chosen ? [chosen, ...data.choices.filter(option => option !== chosen)] : data.choices
        const picks = [{ id: 'classic', label: 'Classic' }, ...candidates.slice(0, 3)]
        for (const pick of picks) {
          try {
            const preview = await api.posterDesign(series, entry.id, 'preview', pick.id, palette)
            setComparison((shown) => [...shown, { ...pick, pages: preview.pages }])
          } catch (error) {
            setComparison((shown) => [...shown, { ...pick, error: error.message }])
          }
        }
      }
      if (action === 'save') {
        await api.posterDesign(series, entry.id, action, layout, palette)
        await onChanged()
        setMessage('Design saved.')
      }
    } catch (error) {
      setMessage(error.message)
    } finally {
      setBusy(false)
    }
  }

  if (!entry.ok || entry.status === 'published') return null
  return <details onToggle={(event) => {
    if (event.currentTarget.open && !data && !busy) run('load')
  }}>
    <summary>Poster design</summary>
    {series === 'release-watch' && layout !== 'classic' && <p>
      Two slides. Extra detail sections and sidekick dialogue go in the caption.
      {entry.files.length > 2 && ' Draw again to replace the longer export.'}
    </p>}
    {entry.files.length > 0 && stale && <p className="warning">Draw again to apply the saved design to the export.</p>}
    {data && <div className="form">
      <div className="row-btns">
        <label>Layout<select value={layout} disabled={busy || disabled} onChange={(event) => {
          setLayout(event.target.value)
          setPages([])
          setComparison([])
        }}>
          <option value="classic">{series === 'release-watch' ? 'Classic GPU Uncle' : 'Classic Daily Dose'}</option>
          <option value="auto">Auto · {data.choices[0]?.label}</option>
          <optgroup label="Recommended">
            {data.choices.slice(0, 3).map((option) =>
              <option key={option.id} value={option.id}>{option.label}</option>)}
          </optgroup>
          {data.choices.length > 3 && <optgroup label="Other compatible layouts">
            {data.choices.slice(3).map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
          </optgroup>}
        </select></label>
        <label>Palette<select value={palette} disabled={busy || disabled || layout === 'classic'} onChange={(event) => {
          setPalette(event.target.value)
          setPages([])
          setComparison([])
        }}>
          <option value="auto">Auto · {data.palettes[data.palette]}</option>
          {Object.entries(data.palettes).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
        <button type="button" className="btn ghost sm" disabled={busy || disabled}
          onClick={() => run('preview')}>Preview pages</button>
        <button type="button" className="btn ghost sm" disabled={busy || disabled}
          onClick={() => run('compare')}>Compare layouts</button>
        <button type="button" className="btn sm" disabled={busy || disabled}
          onClick={() => run('save')}>Save design</button>
      </div>
      {comparison.map((pick) => <section key={pick.id} className="card form">
        <div className="row-btns">
          <strong>{pick.label}</strong>
          {!pick.error && <button type="button" className="btn ghost sm" disabled={busy || disabled}
            onClick={() => { setLayout(pick.id); setPages(pick.pages); setComparison([]) }}>Use this layout</button>}
        </div>
        {pick.error ? <p className="warning">{pick.error}</p> : <div className="showcase-slides">
          {pick.pages.map((page, index) => <img key={index} src={`data:image/jpeg;base64,${page}`}
            alt={`${pick.label}, page ${index + 1}`} />)}
        </div>}
      </section>)}
      {pages.length > 0 && <div className="showcase-slides">
        {pages.map((page, index) => <img key={index} src={`data:image/jpeg;base64,${page}`}
          alt={`Poster preview, page ${index + 1}`} />)}
      </div>}
    </div>}
    <p role="status" className="small muted">{busy ? 'Working…' : message}</p>
  </details>
}
