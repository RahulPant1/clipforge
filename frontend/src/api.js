async function req(path, opts = {}, read = (response) => response.json()) {
  const r = await fetch(`/api${path}`, opts)
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join(', ') : body.detail
    throw new Error(detail || `${r.status} ${r.statusText}`)
  }
  return r.status === 204 ? null : read(r)
}

const json = (method, body) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

const podcastEpisode = (show, id) => `/podcast-stories/episodes/${encodeURIComponent(show)}/${encodeURIComponent(id)}`

export const api = {
  posterDesign: (series, id, action, layout, palette) => {
    const path = `/${series}/${encodeURIComponent(id)}/design`
    if (!action) return req(path)
    const q = new URLSearchParams({ layout, palette })
    return req(`${path}${action === 'preview' ? '/preview' : ''}?${q}`,
      { method: action === 'preview' ? 'POST' : 'PUT' })
  },
  podcastEpisodes: () => req('/podcast-stories/episodes'),
  podcastImport: (body) => req('/podcast-stories/episodes', json('POST', body)),
  podcastFeed: (url) => req(`/podcast-stories/feed?url=${encodeURIComponent(url)}`),
  podcastRun: (show, id, stage) => req(`${podcastEpisode(show, id)}/run`, json('POST', { stage })),
  podcastOutcomes: (show, id, key, values) =>
    req(`${podcastEpisode(show, id)}/outcomes/${encodeURIComponent(key)}`, json('PUT', values)),
  podcastStories: (filters) => req(`/podcast-stories/stories?${new URLSearchParams(filters)}`),
  podcastEpisode: (show, id) => req(podcastEpisode(show, id)),
  podcastFile: (show, id, path) => req(`${podcastEpisode(show, id)}/file?path=${encodeURIComponent(path)}`,
    {}, (r) => r.text()),
  podcastAudio: (show, id, start, end) => `/api${podcastEpisode(show, id)}/audio?start=${start}&end=${end}`,
  podcastListen: (show, id, key, done, note) =>
    req(`${podcastEpisode(show, id)}/listening`, json('PUT', { key, done, note })),
  gpu: () => req('/system/gpu'),
  checkExport: src => req(src.split('?')[0].slice('/api'.length) + '/quality', { method: 'POST' }),
  health: () => req('/health'),
  captionPresets: () => req('/caption-presets'),
  brandVoice: () => req('/brand-voice'),
  sounds: () => req('/sounds'),
  brandKit: () => req('/brand-kit'),
  saveBrandKit: (kit) => req('/brand-kit', json('PUT', kit)),
  uploadLogo: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return req('/brand-kit/logo', { method: 'POST', body: fd })
  },
  ttsStatus: (refresh) => req(`/tts/status${refresh ? '?refresh=true' : ''}`),
  voices: () => req('/voices'),
  createVoice: (name, description, consent) => req('/voices', json('POST', { name, description, consent })),
  updateVoice: (id, changes) => req(`/voices/${id}`, json('PATCH', changes)),
  deleteVoice: (id) => req(`/voices/${id}`, { method: 'DELETE' }),
  addRecordings: (id, files, style) => {
    const fd = new FormData()
    for (const f of files) fd.append('files', f, f.name || 'recording.webm')
    fd.append('style', style || '')
    return req(`/voices/${id}/recordings`, { method: 'POST', body: fd })
  },
  editRecording: (id, file, changes) => req(`/voices/${id}/recordings/${file}`, json('PATCH', changes)),
  deleteRecording: (id, file) => req(`/voices/${id}/recordings/${file}`, { method: 'DELETE' }),
  buildVoice: (id, style, sampleText) =>
    req(`/voices/${id}/build`, json('POST', { style: style || '', sample_text: sampleText || '' })),
  speak: (id, text, language, version) =>
    req(`/voices/${id}/speak`, json('POST', { text, language: language || '', version: version ?? null })),
  pronunciations: () => req('/pronunciations'),
  savePronunciations: (aliases) => req('/pronunciations', json('PUT', { aliases })),
  calibrateVoice: (id, version) =>
    req(`/voices/${id}/pace${version ? `?version=${version}` : ''}`, { method: 'POST' }),
  compareVoice: (id, text, versions, language) =>
    req(`/voices/${id}/compare`, json('POST', { text, versions, language: language || '' })),
  voiceAudio: (id, kind, name) => `/api/voices/${id}/audio/${kind}/${name}`,
  scriptShorts: () => req('/script-shorts'),
  writeScript: (brief, source_notes = '', aspect = 'portrait') => req('/script-shorts/write', json('POST', { brief, source_notes, aspect })),
  previewScriptMix: (previewId, music, gain) => req('/script-shorts/music/preview',
    json('POST', { preview_id: previewId, music, music_gain_db: gain }), (response) => response.blob()),
  suggestScriptMusic: (text) => req('/script-shorts/music/suggest', json('POST', { text })),
  generateScriptMusic: (prompt, duration) => req('/script-shorts/music', json('POST', { prompt, duration })),
  musicTrack: (name) => `/api/sounds/music/${encodeURIComponent(name)}`,
  themeLibrary: () => req('/script-shorts/themes'),
  saveThemeAsset: (asset) => req('/script-shorts/themes', json('POST', asset)),
  matchTheme: (story) => req('/script-shorts/themes/match', json('POST', story)),
  describeVisualReference: (id) => req(`/script-shorts/images/${id}/reference`, { method: 'POST' }),
  scriptLineAudio: (id, line) => `/api/script-shorts/narration/${id}/lines/${line}/audio`,
  restoreScriptTake: (id, line, body) =>
    req(`/script-shorts/narration/${id}/lines/${line}/restore`, json('POST', body)),
  studioEditLine: (body) => req('/script-shorts/line', json('POST', body)),
  studioPublishCopy: (body) => req('/script-shorts/publish-copy', json('POST', body)),
  scriptStoryboard: (text, count, aspect) => req('/script-shorts/storyboard', json('POST', { text, count, aspect })),
  generateScriptImages: (images) => req('/script-shorts/images', json('POST', { images })),
  storyboardImageJob: (id) => req(`/script-shorts/drafts/${id}/image-job`),
  queueStoryboardImages: (id, indexes) => req(`/script-shorts/drafts/${id}/image-job`, json('POST', indexes)),
  scriptImage: (id) => `/api/script-shorts/images/${id}`,
  cast: () => req('/cast'),
  characters: () => req('/characters'),
  showcase: () => req('/showcase'),
  saveShowcaseSeries: (body) => req('/showcase/series', json('PUT', body)),
  makeShowcasePost: (id) => req('/showcase/generate', json('POST', { id: id || null })),
  editShowcasePost: (id, patch) => req(`/showcase/${encodeURIComponent(id)}`, json('PATCH', patch)),
  showcaseFile: (id, name, v) => `/api/showcase/${encodeURIComponent(id)}/files/${name}?v=${v || 0}`,
  showcaseZip: (id) => `/api/showcase/${encodeURIComponent(id)}/zip`,
  teenTaal: () => req('/teen-taal/episodes'),
  teenTaalHosts: () => req('/teen-taal/hosts'),
  teenTaalSetHosts: (cast) => req('/teen-taal/hosts', json('PUT', { cast })),
  teenTaalEpisode: (id) => req(`/teen-taal/episodes/${encodeURIComponent(id)}`),
  teenTaalNew: (url, number) => req('/teen-taal/episodes', json('POST', { url, number })),
  teenTaalFile: (id, path) => req(`/teen-taal/episodes/${encodeURIComponent(id)}/file?path=${encodeURIComponent(path)}`,
    {}, (r) => r.text()),
  teenTaalPrompt: (id, stage, items) => req(`/teen-taal/episodes/${encodeURIComponent(id)}/prompt/${stage}${items ? `?items=${items.join(',')}` : ''}`),
  teenTaalRun: (id, stage) => req(`/teen-taal/episodes/${encodeURIComponent(id)}/run`, json('POST', { stage })),
  teenTaalListen: (id, key, done, note) =>
    req(`/teen-taal/episodes/${encodeURIComponent(id)}/listening`, json('PUT', { key, done, note })),
  teenTaalAudio: (id, start, end) => `/api/teen-taal/episodes/${encodeURIComponent(id)}/audio?start=${start}&end=${end}`,
  teenTaalSearch: (q) => req(`/teen-taal/search?q=${encodeURIComponent(q)}`),
  releaseWatch: () => req('/release-watch'),
  dailyDose: () => req('/daily-dose'),
  saveDailyDoseSeries: (body) => req('/daily-dose/series', json('PUT', body)),
  dailyDoseReview: (id) => req(`/daily-dose/${encodeURIComponent(id)}/review`),
  dailyDoseEditorialReview: (id) => req(`/daily-dose/${encodeURIComponent(id)}/editorial-review`, { method: 'POST' }),
  drawDailyDose: (id) => req(`/daily-dose/${encodeURIComponent(id)}/render`, json('POST', {})),
  setDailyDose: (id, body) => req(`/daily-dose/${encodeURIComponent(id)}`, json('PATCH', body)),
  recastDailyDose: (id, old, now) => req(`/daily-dose/${encodeURIComponent(id)}/recast`, json('POST', { old, new: now })),
  editDailyDoseLine: (id, body) => req(`/daily-dose/${encodeURIComponent(id)}/line`, json('POST', body)),
  dropDailyDoseCharacter: (id, who) => req(`/daily-dose/${encodeURIComponent(id)}/drop`, json('POST', { who })),
  dailyDoseRefinePrompt: (id, findings) => req(`/daily-dose/${encodeURIComponent(id)}/refine-prompt`, json('POST', { findings: findings || null })),
  dailyDosePrompt: (name) => req(`/daily-dose/prompts/${name}`),
  mediumDrafts: () => req('/medium-drafts'),
  mediumDraft: (name) => req(`/medium-drafts/${encodeURIComponent(name)}`),
  saveMediumDraft: (name, text) => req(`/medium-drafts/${encodeURIComponent(name)}`, json('PUT', { text })),
  newMediumDraft: (title) => req('/medium-drafts', json('POST', { title })),
  mediumVoice: () => req('/medium-drafts/voice'),
  saveMediumVoice: (text) => req('/medium-drafts/voice', json('PUT', { text })),
  mediumDraftPrompt: (idea, form) => req('/medium-drafts/prompt', json('POST', { idea, form })),
  saveDailyDosePrompt: (name, text) => req(`/daily-dose/prompts/${name}`, json('PUT', { text })),
  dailyDoseFile: (id, name, v) => `/api/daily-dose/${encodeURIComponent(id)}/files/${name}?v=${v || 0}`,
  dailyDoseZip: (id) => `/api/daily-dose/${encodeURIComponent(id)}/zip`,
  releaseWatchWeekly: () => req('/release-watch/weekly'),
  drawWeekly: (id) => req(`/release-watch/weekly/${id}/render`, json('POST', {})),
  setWeeklyStatus: (id, status) => req(`/release-watch/weekly/${id}`, json('PATCH', { status })),
  weeklyFile: (id, name, v) => `/api/release-watch/weekly/${id}/files/${name}?v=${v || 0}`,
  saveReleaseWatchSeries: (body) => req('/release-watch/series', json('PUT', body)),
  drawReleaseWatch: (id) => req(`/release-watch/${encodeURIComponent(id)}/render`, json('POST', {})),
  editReleaseWatch: (id, patch) => req(`/release-watch/${encodeURIComponent(id)}`, json('PATCH', patch)),
  setReleaseWatchCandidate: (cid, status) => req(`/release-watch/candidates/${encodeURIComponent(cid)}`, json('PATCH', { status })),
  releaseWatchFile: (id, name, v) => `/api/release-watch/${encodeURIComponent(id)}/files/${name}?v=${v || 0}`,
  releaseWatchZip: (id) => `/api/release-watch/${encodeURIComponent(id)}/zip`,
  releaseWatchMedium: (id) => req(`/release-watch/${encodeURIComponent(id)}/medium`),
  saveReleaseWatchMedium: (id, body) => req(`/release-watch/${encodeURIComponent(id)}/medium`, json('PUT', body)),
  releaseWatchMediumFile: (id) => `/api/release-watch/${encodeURIComponent(id)}/medium.md`,
  explainers: () => req('/explainers'),
  explainerIdeas: () => req('/explainers/ideas'),
  setExplainerIdea: (id, status) => req(`/explainers/ideas/${id}`, json('PATCH', { status })),
  draftExplainerScript: (topic) => req('/explainers/script', json('POST', { topic })),
  startExplainer: (body) => req('/explainers', json('POST', body)),
  explainerVideo: (id) => `/api/explainers/${id}/video`,
  editExplainer: (id, change) => req(`/explainers/${id}/edit`, json('POST', change)),
  characterTask: (id) => req(`/characters/tasks/${id}`),
  createCharacter: (body) => req('/characters', json('POST', body)),
  characterTakes: (body) => req('/characters/takes', json('POST', body)),
  castIdeas: (body) => req('/characters/cast-ideas', json('POST', body)),
  makeCast: (body) => req('/characters/cast', json('POST', body)),
  chooseCharacterTake: (key, take) => req(`/characters/takes/${key}/choose`, json('POST', { take })),
  dropCharacterTakes: (key) => req(`/characters/takes/${key}`, { method: 'DELETE' }),
  characterOutfit: (id, outfit) => req(`/characters/${id}/outfit`, json('POST', { outfit })),
  characterPoses: (id, names) => req(`/characters/${id}/poses`, json('POST', { names })),
  characterPoseUrl: (id, name, v) => `/api/characters/${id}/poses/${name}?v=${v || 0}`,
  editCharacter: (id, body) => req(`/characters/${id}`, json('PATCH', body)),
  deleteCharacter: (id) => req(`/characters/${id}`, { method: 'DELETE' }),
  characterTestClip: (id, line) => req(`/characters/${id}/test-clip`, json('POST', { line })),
  characterTestClipUrl: (id, v) => `/api/characters/${id}/test-clip?v=${v}`,
  characterExpressions: (id, names, strength) => req(`/characters/${id}/expressions`, json('POST', { names, strength })),
  characterExpressionUrl: (id, name, v) => `/api/characters/${id}/expressions/${name}?v=${v}`,
  createPerson: (name, consent, files) => {
    const form = new FormData()
    form.append('name', name)
    form.append('consent', consent ? 'true' : 'false')
    for (const file of files) form.append('files', file)
    return req('/people', { method: 'POST', body: form })
  },
  deletePerson: (id) => req(`/people/${id}`, { method: 'DELETE' }),
  personPhoto: (id, name) => `/api/people/${id}/photos/${name}`,
  describePerson: (id) => req(`/people/${id}/describe`, { method: 'POST' }),
  editPersonDescription: (id, description) => req(`/people/${id}/description`, json('PUT', { description })),
  personVariants: (id) => req(`/people/${id}/variants`, { method: 'POST' }),
  choosePersonVariant: (id, body) => req(`/people/${id}/choose`, json('POST', body)),
  stories: () => req('/stories'),
  startStory: (body) => req('/stories', json('POST', body)),
  storyTemplates: () => req('/story-templates'),
  activity: () => req('/activity'),
  parts: () => req('/parts'),
  saveParts: (body) => req('/parts', json('PUT', body)),
  dismissAttention: (key) => req('/activity/dismiss', json('POST', { key })),
  stopWork: (kind, id) => req('/activity/stop', json('POST', { kind, id })),
  systemCheck: () => req('/system/check'),
  recommendFormat: (brief) => req(`/create/recommend?${new URLSearchParams({ brief })}`),
  storyEstimate: (params) => req(`/stories/estimate?${new URLSearchParams(params)}`),
  series: () => req('/series'),
  createSeries: (body) => req('/series', json('POST', body)),
  editStory: (id, change) => req(`/stories/${id}/edit`, json('POST', change)),
  retryStoryEdit: (id) => req(`/stories/${id}/edit/retry`, { method: 'POST' }),
  scheduleStoryEdit: (id, change, at) => req(`/stories/${id}/schedule`, json('PUT', { change, at })),
  unscheduleStoryEdit: (id) => req(`/stories/${id}/schedule`, { method: 'DELETE' }),
  storyFile: (id, name) => `/api/stories/${id}/files/${name}`,
  saveScriptImage: (id, motion, aspect, prompt = '') => req(`/script-shorts/images/${id}/broll`, json('POST', { motion, aspect, prompt })),
  planScriptBroll: (previewId, assets) =>
    req('/script-shorts/broll-plan', json('POST', { preview_id: previewId, assets })),
  reviewScriptTake: (id, line) =>
    req(`/script-shorts/narration/${id}/lines/${line}/suggest`, { method: 'POST' }),
  scriptExports: () => req('/script-shorts/exports'),
  scriptDrafts: () => req('/script-shorts/drafts'),
  saveScriptDraft: (body) => req('/script-shorts/drafts', json('POST', body)),
  scriptNarration: (id) => req(`/script-shorts/narration/${id}`),
  retakeScriptLine: (id, line, body) =>
    req(`/script-shorts/narration/${id}/lines/${line}/retake`, json('POST', body)),
  previewScriptNarration: (body) => req('/script-shorts/narration', json('POST', body)),
  scriptNarrationAudio: (id) => `/api/script-shorts/narration/${id}/audio`,
  previewScriptScene: (index, body) =>
    req(`/script-shorts/preview-scene/${index}`, json('POST', body), (response) => response.blob()),
  previewScriptCut: (body) => req('/script-shorts/preview-cut', json('POST', body), async (response) => ({
    blob: await response.blob(),
    token: response.headers.get('X-Cut-Token'),
    boundaries: response.headers.get('X-Scene-Boundaries')?.split(',').map(Number),
  })),
  checkScriptCut: (body) => req('/script-shorts/check-cut', json('POST', body)),
  createScriptShort: (body) => req('/script-shorts', json('POST', body)),
  scriptShortFile: (id, name) => `/api/script-shorts/${id}/files/${name}`,
  scriptThumbnails: (body) => req('/script-shorts/thumbnails', json('POST', body)),
  chooseExportThumbnail: (id, body) => req(`/script-shorts/${id}/thumbnail`, json('POST', body)),
  exportToShorts: (id, body) => req(`/script-shorts/${id}/to-shorts`, json('POST', body)),
  revoiceList: () => req('/revoice'),
  revoice: (id) => req(`/revoice/${id}`),
  createRevoice: (file, name, recorded = false) => {
    const fd = new FormData()
    fd.append('file', file, file.name || 'narration.webm')
    fd.append('name', name || '')
    if (recorded) fd.append('recorded', 'true')
    return req('/revoice', { method: 'POST', body: fd })
  },
  putRevoice: (id, body) => req(`/revoice/${id}`, json('PUT', body)),
  generateRevoice: (id, lines) => req(`/revoice/${id}/generate`, json('POST', { lines: lines ?? null })),
  reviewRevoiceTake: (id, line) => req(`/revoice/${id}/lines/${line}/review-take`, { method: 'POST' }),
  pickupRevoice: (id, line, text) => req(`/revoice/${id}/lines/${line}/pickup`, json('POST', { expected_text: text })),
  pickupRevoiceBatch: (id, texts) => req(`/revoice/${id}/pickups`, json('POST', { expected_texts: texts })),
  convertRevoice: (id, voice, version) => req(`/revoice/${id}/convert`, json('POST', { voice, version })),
  deleteRevoice: (id) => req(`/revoice/${id}`, { method: 'DELETE' }),
  revoiceFile: (id, name, v) => `/api/revoice/${id}/files/${name}${v ? `?v=${v}` : ''}`,
  removeLogo: () => req('/brand-kit/logo', { method: 'DELETE' }),
  logoUrl: (v) => `/api/brand-kit/logo.png?v=${v}`,
  endCardUrl: (v) => `/api/brand-kit/end-card.png?v=${v}`,
  saveBrandVoice: (voice) => req('/brand-voice', json('PUT', voice)),
  audiences: () => req('/audiences'),
  saveAudiences: (platforms) => req('/audiences', json('PUT', { platforms })),
  voiceSuggestions: () => req('/brand-voice/suggestions'),
  listJobs: () => req('/jobs'),
  eventsUrl: () => '/api/events',
  createJob: (url, num_clips, mode, topic = '', hinglish = true, known = {}) =>
    req('/jobs', json('POST', { url, num_clips, mode, topic, hinglish, ...known })),
  createBatch: (urls, num_clips, mode, topic = '', hinglish = true, info = {}, whisper_model = null, post_language = 'auto') =>
    req('/jobs/batch', json('POST', { urls, num_clips, mode, topic, hinglish, info, whisper_model, post_language })),
  batchExpand: (text) => req('/batch/expand', json('POST', { text })),
  uploadJob: (file, num_clips, mode, topic = '', hinglish = true, purpose = 'create', whisperModel = null, recorded = false,
    postLanguage = 'auto') => {
    const fd = new FormData()
    fd.append('purpose', purpose)
    if (recorded) fd.append('recorded', 'true')
    fd.append('file', file)
    fd.append('num_clips', num_clips)
    fd.append('mode', mode)
    fd.append('topic', topic)
    fd.append('hinglish', hinglish)
    fd.append('post_language', postLanguage)
    if (whisperModel) fd.append('whisper_model', whisperModel)
    return req('/jobs/upload', { method: 'POST', body: fd })
  },
  scriptState: (id) => req(`/jobs/${id}/script`),
  postLanguage: (id) => req(`/jobs/${id}/post-language`),
  setPostLanguage: (id, language) => req(`/jobs/${id}/post-language`, json('PUT', { language })),
  setScript: (id, hinglish) => req(`/jobs/${id}/script`, json('POST', { hinglish })),
  deleteJob: (id) => req(`/jobs/${id}`, { method: 'DELETE' }),
  downloader: () => req('/downloader'),
  rollbackDownloader: () => req('/downloader/rollback', { method: 'POST' }),
  updateDownloaderAndRetry: (id) => req(`/jobs/${id}/downloader-update`, { method: 'POST' }),
  recoverSource: (id, file) => {
    const form = new FormData()
    form.append('file', file)
    return req(`/jobs/${id}/recover-source`, { method: 'POST', body: form })
  },
  retry: (id, topic) => req(`/jobs/${id}/retry`, topic == null ? { method: 'POST' } : json('POST', { topic })),
  transcript: (id) => req(`/jobs/${id}/transcript`),
  waveform: (id) => req(`/jobs/${id}/waveform`),
  words: (id, start, end) => req(`/jobs/${id}/words?start=${start}&end=${end}`),
  editWord: (id, edit) => req(`/jobs/${id}/words`, json('PATCH', edit)),
  replaceWords: (id, body) => req(`/jobs/${id}/transcript/replace`, json('POST', body)),
  vocabulary: () => req('/vocabulary'),
  saveVocabulary: (terms) => req('/vocabulary', json('PUT', { terms })),

  // review & editing
  editClip: (id, index, changes) => req(`/jobs/${id}/clips/${index}`, json('PATCH', changes)),
  addClip: (id, clip) => req(`/jobs/${id}/clips`, json('POST', clip)),
  produce: (id, confirm = false, originalAudio = false) =>
    req(`/jobs/${id}/produce`, json('POST', { confirm, original_audio: originalAudio })),
  validation: (id) => req(`/jobs/${id}/validation`),
  learnNotes: (id) => req(`/jobs/${id}/learn`),
  makeLearn: (id) => req(`/jobs/${id}/learn`, { method: 'POST' }),
  restoreSource: (id) => req(`/jobs/${id}/source/restore`, { method: 'POST' }),
  dub: (id, index) => req(`/jobs/${id}/clips/${index}/dub`),
  putDub: (id, index, body) => req(`/jobs/${id}/clips/${index}/dub`, json('PUT', body)),
  generateDub: (id, index, lines, activate = false) =>
    req(`/jobs/${id}/clips/${index}/dub/generate`, json('POST', { lines: lines ?? null, activate })),
  draftDubs: (id, body) => req(`/jobs/${id}/dub/drafts`, json('POST', body)),
  previewDub: (id, index, pacing, smartMaxSeconds) => req(
    `/jobs/${id}/clips/${index}/dub/preview`, json('POST', { pacing, smart_max_seconds: smartMaxSeconds }),
  ),
  narrationOptions: () => req('/narration/options'),
  dubTiming: (id, index) => req(`/jobs/${id}/clips/${index}/dub/timing`),
  exportPreview: (id, index, range) => req(`/jobs/${id}/clips/${index}/export-preview`, json('POST', range)),
  uploadBroll: (id, index, file) => {
    const body = new FormData()
    body.append('file', file)
    return req(`/jobs/${id}/clips/${index}/broll`, { method: 'POST', body })
  },
  suggestBroll: (id, index) => req(`/jobs/${id}/clips/${index}/broll/suggestions`),
  brollAssetUrl: (asset) => `/api/broll/assets/${asset}`,
  useBroll: (id, index, asset) => req(`/jobs/${id}/clips/${index}/broll/use/${asset}`, { method: 'POST' }),
  dubSourceAudio: (id, index, line) => `/api/jobs/${id}/clips/${index}/dub/lines/${line}/source-audio`,
  suggestDubSpeakers: (id, index) =>
    req(`/jobs/${id}/clips/${index}/dub/speaker-suggestions`, { method: 'POST' }),
  reviewDubTake: (id, index, line) =>
    req(`/jobs/${id}/clips/${index}/dub/lines/${line}/review-take`, { method: 'POST' }),
  suggestDubLine: (id, index, line, shorten = false) =>
    req(`/jobs/${id}/clips/${index}/dub/lines/${line}/suggest${shorten ? '?shorten=true' : ''}`, { method: 'POST' }),
  queueNarration: (id, body) => req(`/jobs/${id}/dub/batch`, json('POST', body)),
  retryNarration: (id) => req(`/jobs/${id}/dub/batch/retry`, { method: 'POST' }),
  deleteDub: (id, index) => req(`/jobs/${id}/clips/${index}/dub`, { method: 'DELETE' }),
  reviewClip: (id, index) => req(`/jobs/${id}/clips/${index}/review`, { method: 'POST' }),
  jobFit: (id) => req(`/jobs/${id}/fit`),
  explainFit: (id, clips = []) => req(`/jobs/${id}/fit`, json('POST', { clips })),
  hookVariants: (id, index) => req(`/jobs/${id}/clips/${index}/hooks`, { method: 'POST' }),
  scenes: (id) => req(`/jobs/${id}/scenes`),
  suggestInserts: (id, index) => req(`/jobs/${id}/clips/${index}/inserts/suggest`, { method: 'POST' }),
  people: (id, index) => req(`/jobs/${id}/clips/${index}/people`),
  crop: (id, index) => req(`/jobs/${id}/clips/${index}/crop`),
  coverFrames: (id, index) => req(`/jobs/${id}/clips/${index}/cover/frames`),
  editCover: (id, index, body) => req(`/jobs/${id}/clips/${index}/cover`, json('POST', body)),
  editQuote: (id, index, text) => req(`/jobs/${id}/clips/${index}/quote`, json('POST', { text })),
  rerender: (id, index) => req(`/jobs/${id}/clips/${index}/render`, { method: 'POST' }),
  regenerate: (id, index, platform, angle) => req(`/jobs/${id}/clips/${index}/content/${platform}`,
    angle ? json('POST', { angle }) : { method: 'POST' }),
  jobPlan: (id) => req(`/jobs/${id}/plan`),
  editPost: (id, index, platform, changes) =>
    req(`/jobs/${id}/clips/${index}/content/${platform}`, json('PATCH', changes)),

  fileUrl: (id, name, v) => `/api/jobs/${id}/files/${name}${v ? `?v=${v}` : ''}`,
  exportUrl: (id) => `/api/jobs/${id}/export.zip`,
  library: () => req('/library'),
  lookup: (url) => req(`/library/lookup?url=${encodeURIComponent(url)}`),
  discover: (topic, cc, min, max, queries = []) => {
    const q = new URLSearchParams({ topic, cc, min_minutes: min, max_minutes: max })
    queries.forEach((x) => q.append('queries', x))
    return req(`/discover?${q}`)
  },
  discoverExpand: (topic) => req('/discover/expand', json('POST', { topic })),
  discoverJudge: (id, topic) => req('/discover/judge', json('POST', { id, topic })),
  discoverScore: (id, topic) => req(`/discover/score?${new URLSearchParams({ id, topic })}`),
  historyUrl: () => '/api/library/history.xlsx',
}
