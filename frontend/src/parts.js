// The app's four parts (backend app/parts.py): each has a home tile, its own rail and an on/off switch.
// Screen ids are the App's `selectedId` values; a job id (a video project) belongs to Clips.

export const VIDEO_SHORTS = 'video-shorts'
export const LEARN_VIDEO = 'learn-video'
export const IDEA = 'idea'
export const STORY = 'story'
export const EXPLAINER = 'explainer'
export const SCRIPT_SHORT = 'script-short'
export const CHARACTERS = 'characters'
export const SPEECH = 'your-voice'
export const REVOICE = 'revoice'
export const RELEASE_WATCH = 'release-watch'
export const SHOWCASE = 'showcase'
export const TEEN_TAAL = 'teen-taal'
export const DAILY_DOSE = 'daily-dose'
export const MEDIUM_DRAFTS = 'medium-drafts'
// shared screens: they keep the part you are in
export const ACTIVITY = 'activity'
export const READY = 'ready'
export const SETTINGS = 'settings'
export const VOICE = 'brand-voice'
export const KIT = 'brand-kit'
export const AUDIENCE = 'audiences'

export const PART_ORDER = ['clips', 'create', 'voice', 'social']

export const PART_INFO = {
  clips: { icon: '🎬', label: 'Clips', blurb: 'Long video → Shorts and posts' },
  create: { icon: '🎨', label: 'Create', blurb: 'Stories, explainers, narrated shorts, characters' },
  voice: { icon: '🎙', label: 'Voice', blurb: 'Voice Library, re-voice a recording' },
  social: { icon: '📣', label: 'Social', blurb: 'Release Watch, Daily Dose, Podcast Stories, Medium' },
}

// The rail inside each part (the part's own home is its first entry, added by the App)
export const PART_SCREENS = {
  clips: [{ id: VIDEO_SHORTS, label: 'New job' }, { id: LEARN_VIDEO, label: 'Study notes from a video' }],
  create: [{ id: IDEA, label: 'From an idea' }, { id: STORY, label: 'Stories' }, { id: EXPLAINER, label: 'Explainers' },
    { id: SCRIPT_SHORT, label: 'Narrated short' }, { id: CHARACTERS, label: 'Characters' }],
  voice: [{ id: SPEECH, label: 'Voice Library' }, { id: REVOICE, label: 'Re-voice a recording' }],
  social: [{ id: RELEASE_WATCH, label: 'Release Watch' }, { id: DAILY_DOSE, label: 'Daily Dose' }, { id: TEEN_TAAL, label: 'Podcast Stories' },
    { id: MEDIUM_DRAFTS, label: 'Medium drafts' }],
}

// Activity / "Needs you" kinds → part (backend parts.KIND_PART)
export const KIND_PART = { video: 'clips', story: 'create', story_edit: 'create', explainer: 'create',
  explainer_edit: 'create', studio: 'create', storyboard: 'create', character: 'create' }

/** The part a screen belongs to: the current part when it lists the screen, else the first
 * part that does, Clips for a video project, undefined for shared screens (they keep the current part). */
export function partFor(id, current, jobs = []) {
  if (id === null || id === undefined) return undefined
  if (current && PART_SCREENS[current].some((screen) => screen.id === id)) return current
  const owner = PART_ORDER.find((part) => PART_SCREENS[part].some((screen) => screen.id === id))
  if (owner) return owner
  if (jobs.some((job) => job.id === id)) return 'clips'
  return undefined
}

/** Parts switched on, in order; every part counts as on until the list has loaded. */
export function enabledParts(list) {
  return PART_ORDER.filter((part) => !list || list.find((entry) => entry.id === part)?.on !== false)
}
