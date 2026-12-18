import { useEffect, useState } from 'react'
import { api } from '../../api.js'
import { PLATFORMS } from '../../util.js'
import PostEditor from '../PostEditor.jsx'
import { FitBadges, useJobFit } from '../FitPanel.jsx'
import ContentPlan from '../ContentPlan.jsx'

export default function PostsStep({ initialPlatform, job, busy, act, go, selectedClip, onSelectClip }) {
  const [platform, setPlatform] = useState(initialPlatform || 'youtube')
  const fits = useJobFit(job)
  const [language, setLanguage] = useState(null)
  useEffect(() => { api.postLanguage(job.id).then(setLanguage).catch(() => {}) }, [job.id, job.updated_at])
  const chooseLanguage = (choice) => act(() => api.setPostLanguage(job.id, choice)).then(setLanguage).catch(() => {})
  const clips = job.clips.filter((c) => c.approved && (c.file || Object.keys(c.content || {}).length))

  const count = (p, status) => clips.filter((c) => c.content?.[p] && (!status || c.content[p].status !== 'draft')).length

  return (
    <div>
      <div className="step-head">
        <div>
          <h2>Posts</h2>
          <p className="muted">
            Edit the copy, try a <b>🎲 New angle</b> if it feels samey, and mark each one <b>Approved</b> when it's
            ready. Add examples under <b>Brand → Writing style</b> to guide the tone.
          </p>
        </div>
      </div>

      {language && <div className="post-language">
        <label>Posts in <select value={language.choice} disabled={busy}
          onChange={(event) => chooseLanguage(event.target.value)}>
          <option value="auto">Auto: {language.choice === 'auto' ? `${language.name} (${language.why})` : 'the language spoken'}</option>
          <option value="english">English</option>
          <option value="hinglish">Hinglish (Latin letters)</option>
          <option value="hindi">Hindi (Devanagari)</option>
        </select></label>
        <span className="muted small">New posts, 🎲 New angle and Write it this way use it; posts already written stay.</span>
      </div>}

      <ContentPlan job={job} busy={busy} act={act}
        onPick={(key, index) => { setPlatform(key); onSelectClip(index) }} />

      <div className="ptabs big">
        {PLATFORMS.map((p) => (
          <button key={p.key} className={platform === p.key ? 'on' : ''} onClick={() => setPlatform(p.key)}>
            <span className="picon">{p.icon}</span> {p.label}
            <span className="cnt">{count(p.key, 'ok')}/{clips.length}</span>
          </button>
        ))}
      </div>

      <label>Short <select value={selectedClip ?? ''}
        onChange={(event) => onSelectClip(event.target.value ? Number(event.target.value) : null)}>
        <option value="">All shorts</option>
        {clips.map((clip) => <option key={clip.index} value={clip.index}>{clip.title}</option>)}
      </select></label>
      <div className="post-rows">
        {clips.filter((c) => selectedClip == null || c.index === selectedClip).map((c) => (
          <div key={c.index} className="post-row">
            <div className="post-clip">
              {c.file ? (
                <img src={api.fileUrl(job.id, c.file.replace('.mp4', '.jpg'), c.version)} alt="" />
              ) : (
                <div className="placeholder sm">not rendered</div>
              )}
              <b>#{c.index} {c.title}</b>
              <span className="muted">“{c.hook}”</span>
              {fits?.clips?.[c.index] && <span className="small">Fit here <FitBadges fit={fits.clips[c.index]} only={platform} />
                {fits.clips[c.index].platforms[platform].why && <span className="muted"> {fits.clips[c.index].platforms[platform].why}</span>}</span>}
            </div>
            <PostEditor job={job} clip={c} platform={platform} busy={busy} act={act}
              fitScore={fits?.clips?.[c.index]?.platforms?.[platform]?.score} fitMin={fits?.post_fit_min || 0}
              language={language?.name} />
          </div>
        ))}
      </div>

      <div className="footer-bar">
        <span className="muted">Approved posts move to the Publish checklist.</span>
        <button className="primary" onClick={() => go('publish')}>Publish checklist →</button>
      </div>
    </div>
  )
}
