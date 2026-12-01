// Shot QA scorecard for the current full cut: one row per scene, failures first, plain-language checks.
const NAMES = {
  identity: 'Same face as the reference',
  motion: 'Movement (not frozen, not chaotic)',
  jumps: 'No jump inside the scene',
  eyeline: 'Head turned the planned way',
  captions: 'Captions clear of faces',
  loudness: 'Loudness for upload',
  true_peak: 'No clipping',
}

const mark = (passed) => passed === null ? '–' : passed ? '✓' : '✕'
const shown = (value) => Array.isArray(value) ? (value.length ? value.map((t) => `${t.toFixed(2)} s`).join(', ') : 'none')
  : value === null ? 'not measured' : String(value)

function Check({ check }) {
  return <li className={`shot-check ${check.passed === false ? 'fail' : ''}`}>
    <span aria-hidden="true">{mark(check.passed)}</span>
    <span>{NAMES[check.name] ?? check.name}</span>
    <span className="muted small">{shown(check.value)} · target {check.target}</span>
  </li>
}

export default function ShotCheck({ report, onSelect }) {
  if (!report) return null
  const failing = report.shots.filter((shot) => !shot.passed).length
  const overall = report.overall.filter((check) => check.passed === false).length
  return <div className="card shot-check-card" aria-label="Shot check">
    <h4>{failing || overall ? `${failing} scene${failing === 1 ? '' : 's'} and ${overall} overall check${overall === 1 ? '' : 's'} need attention`
      : 'Every measured check passed'}</h4>
    <ul className="shot-checks">{report.overall.map((check) => <Check key={check.name} check={check} />)}</ul>
    {report.shots.map((shot, index) => ({ shot, index }))
      .sort((a, b) => Number(a.shot.passed) - Number(b.shot.passed) || a.index - b.index)
      .map(({ shot, index }) => <details key={index} open={!shot.passed}>
        <summary>
          <button type="button" className="btn sm ghost" onClick={() => onSelect(index)}>Scene {index + 1}</button>
          {' '}{shot.passed ? '✓' : '✕'} <span className="muted small">{shot.start.toFixed(2)}–{shot.end.toFixed(2)} s</span>
        </summary>
        <ul className="shot-checks">{shot.checks.map((check) => <Check key={check.name} check={check} />)}</ul>
      </details>)}
    <p className="muted small">– = not measured (no reference image, no face found, or no audio). Head turn is not gaze.</p>
  </div>
}
