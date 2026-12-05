// "Report a problem": downloads a zip with this item's settings, progress, errors and log lines plus the machine's
// GPU/RAM/versions (backend app/diagnostics.py). No video, audio, photos or transcripts go in it.
export default function ReportProblem({ kind, id, label = 'Report a problem' }) {
  return <a className="report-problem small" href={`/api/diagnostics/${kind}/${encodeURIComponent(id)}`} download
    title="Downloads a zip of this item's settings, progress, errors and log lines (no video, audio or photos) to share">
    {label}</a>
}
