import { expect, test } from '@playwright/test'

async function studio(page) {
  const parts = ['Clips', 'Create', 'Voice', 'Social'].map(label => ({
    id: label.toLowerCase(), label, blurb: `Description for ${label}`, on: true,
  }))
  const episode = { id: 'e1', show: 'sample', show_title: 'Sample Podcast', items: [], stages: [],
    collections: [], listening: {}, texts: {}, progress: [] }
  const responses = {
    cast: { items: [] }, 'script-shorts/themes': { items: [] }, 'script-shorts/drafts/named/image-job': { job: null },
    'system/gpu': { gpu: { name: 'RTX', total_gb: 8, used_gb: 4, utilization: 61 } },
    'medium-drafts': { drafts: [{ name: 'demo.md', title: 'Sunday Market', modified: '2026-12-01', kind: 'story' }] },
    'medium-drafts/demo.md': { name: 'demo.md', text: 'Original', missing: [], modified: '2026-12-01' },
    parts: { parts }, jobs: [], health: { api: 'ok', ollama: { ok: true, model: 'local' } },
    'system/check': { ready: false, fail: 1, checks: [{ id: 'model', label: 'Local model', area: 'video',
      state: 'fail', fix: 'Install the model' }] },
    activity: { items: [{ kind: 'teen-taal', id: 'sample:e1:prepare', state: 'running', waiting_for_gpu: true,
      kind_label: 'Podcast Stories', open: { screen: 'teen-taal', id: 'e1', show: 'sample' } }],
      attention: [{ key: 'job', part: 'clips', kind: 'video', kind_label: 'Video job', text: 'Review' }] },
    'podcast-stories/episodes/sample/e1': episode, 'podcast-stories/episodes': { episodes: [] },
    'teen-taal/episodes': { episodes: [] }, 'release-watch': { history: [], cadence: {} },
    'daily-dose': { items: [], history: [], characters: [], series: { cast: [] }, cadence: {}, formats: {} },
    vocabulary: { terms: [] }, voices: { voices: [] }, revoice: { items: [] }, stories: { items: [] },
    explainers: { items: [] }, 'script-shorts/exports': { items: [] }, 'script-shorts/drafts': { items: [] }, characters: { items: [], tasks: [] },
  }
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname.slice(5)
    if (path === 'events') return route.fulfill({ status: 204 })
    if (!responses[path]) {
      errors.push('Unexpected request ' + path)
      return route.fulfill({ status: 404 })
    }
    return route.fulfill({ json: responses[path] })
  })
  await page.goto('/')
  await expect(page.getByText('Description for Social')).toBeVisible()
  return errors
}

for (const width of [390, 1366]) {
  test(`Home shortcuts and navigation at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 })
    const errors = await studio(page)
    await expect(page.locator('.part-tile svg')).toHaveCount(4)
    await expect(page.locator('.part-tile .badge')).toHaveText('1')
    for (const [shortcut, heading] of [['Make shorts', 'Make shorts from a video'],
      ['Start from an idea', 'Start from an idea'], ['Re-voice a recording', 'Re-voice a recording'],
      ['Review Daily Dose', 'Daily Dose']]) {
      await page.getByRole('button', { name: shortcut, exact: true }).click()
      await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      if (width === 390) await page.getByRole('button', { name: 'Menu', exact: true }).click()
      await page.getByRole('button', { name: 'Home', exact: true }).click()
    }
    await page.getByText(/View fixes/).click()
    await expect(page.getByText(/Install the model/)).toBeVisible()
    expect(errors).toEqual([])
  })
}

test('Activity opens the correct podcast while it waits for the GPU', async ({ page }) => {
  const errors = await studio(page)
  await page.locator('aside').getByText('Activity').click()
  await expect(page.getByText(/GPU utilization · 61%/)).toBeVisible()
  await expect(page.getByText('Background queue · Waiting for GPU')).toBeVisible()
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Sample Podcast' })).toBeVisible()
  expect(errors).toEqual([])
})

test('finds a draft and restores unsaved text without overwriting the saved document', async ({ page }) => {
  const errors = await studio(page)
  await page.getByLabel('Filter by part').selectOption('create')
  await expect(page.getByText('Sunday Market')).toHaveCount(0)
  await page.getByLabel('Filter by part').selectOption('social')
  await page.getByLabel('Filter by status').selectOption('draft')
  await page.getByLabel('Search projects').fill('market')
  await page.getByRole('button', { name: 'Open Sunday Market' }).click()
  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  await page.getByLabel('Draft text').fill('Unsaved local text')
  await page.reload()
  await page.getByRole('button', { name: 'Open Sunday Market' }).click()
  await expect(page.getByText('Original', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Restore', exact: true }).click()
  await expect(page.getByLabel('Draft text')).toHaveValue('Unsaved local text')
  await page.getByText('Cancel', { exact: true }).click()
  await expect(page.getByText('Discard backup')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('estimates reset on GPU waits and stage changes', async ({ page }) => {
  await studio(page)
  const values = await page.evaluate(async () => {
    const { estimates } = await import('/src/components/Hardware.jsx')
    const samples = new Map()
    const item = { id: 'a', kind: 'video', stage: 'selecting', state: 'running' }
    const eta = (now, patch) => estimates([{ ...item, ...patch }], samples, now)[0].eta ?? null
    return [eta(0, { progress: 0 }), eta(5000, { progress: 0.5 }), eta(10000, { progress: 0.6, stage: 'writing' }),
      eta(20000, { progress: 0.7, stage: 'writing', waiting_for_gpu: true }), samples.size]
  })
  expect(values).toEqual([null, 5, null, null, 0])
})

test('recovers a browser-only narration after switching to a named draft', async ({ page }) => {
  const errors = await studio(page)
  await page.route('**/api/script-shorts', route => route.fulfill({ json: { assets: [], items: [] } }))
  await page.route('**/api/caption-presets', route => route.fulfill({ json: { presets: [] } }))
  await page.route('**/api/script-shorts/drafts', route => route.fulfill({ json: { items: [
    { id: 'named', title: 'Other script', text: 'Saved narration', voice: '', assets: [], section: 'script' },
  ] } }))
  await page.locator('.part-tile').filter({ hasText: 'Description for Create' }).click()
  await page.locator('.rail-sub').filter({ hasText: 'Narrated short' }).click()
  const script = page.locator('textarea[rows="7"]')
  await script.fill('Local narration in progress')
  await page.getByLabel('Saved drafts').selectOption('named')
  await page.getByRole('button', { name: 'Open draft' }).click()
  await expect(script).toHaveValue('Saved narration')
  await page.getByRole('button', { name: 'Home', exact: true }).click()
  await page.getByRole('button', { name: 'Open Local narration in progress' }).click()
  await page.getByRole('button', { name: 'Restore', exact: true }).click()
  await expect(script).toHaveValue('Local narration in progress')
  expect(errors).toEqual([])
})
