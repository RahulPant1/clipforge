import { expect, test } from '@playwright/test'

test('opens a bilingual story, retries a failed file and shows the updated review status', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 })
  const item = {
    id: 'e7-01', title_en: 'The market anecdote', title_hi: 'मंडी का क़िस्सा', spans: [['00:30', '01:20']],
    type: 'anecdote', worth: 5, teller: 'Guest', status: { kind: 'story' }, review: 'changes_since_review',
    files: ['items/e7-01-market/story.en.md', 'items/e7-01-market/story.hi.md'],
  }
  const episode = { id: 'episode', show: 'sample', show_title: 'Sample Podcast', title: 'Local markets' }
  let failedOnce = false
  await page.route('**/api/podcast-stories/**', async (route) => {
    const url = new URL(route.request().url())
    if (url.pathname.endsWith('/stories')) {
      return route.fulfill({ json: { results: [{ ...item, ...episode, id: item.id, episode: episode.id }], total: 1 } })
    }
    if (url.pathname.endsWith('/episodes')) return route.fulfill({ json: { episodes: [episode] } })
    if (url.pathname.endsWith('/file')) {
      if (url.searchParams.get('path').endsWith('.en.md')) {
        if (!failedOnce) {
          failedOnce = true
          return route.fulfill({ status: 503, json: { detail: 'Temporarily unavailable' } })
        }
        return route.fulfill({ body: '# Market draft\n\n[Original episode](https://example.test/episode)' })
      }
      return route.fulfill({ body: '# हिंदी मसौदा\nमंडी की कहानी' })
    }
    return route.fulfill({ json: { ...episode, items: [item], collections: [], listening: {}, stages: [], progress: [], texts: {} } })
  })
  await page.goto('/tests/smoke.html')
  const result = page.getByRole('button', { name: /The market anecdote/ })
  await expect(result).toContainText('Changes since review')
  await result.click()
  await expect(page.getByRole('alert')).toContainText('Could not load English')
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByRole('heading', { name: 'Market draft' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'हिंदी मसौदा' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Original episode' })).toHaveAttribute('href', 'https://example.test/episode')
  await page.getByRole('button', { name: 'Refresh progress' }).click()
  await expect(page.getByRole('button', { name: 'Workflow' })).toBeVisible()
  await page.getByRole('group', { name: 'Reading language' }).getByRole('button', { name: 'English' }).click()
  await expect(page.getByRole('heading', { name: 'हिंदी मसौदा' })).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('previews a scene and exports with the full-cut preview token', async ({ page }) => {
  const take = { id: 'narration', duration: 5, version: 1, lines: [{ text: 'A short script.', start: 0, end: 5 }] }
  await page.addInitScript((preview) => localStorage.setItem('clipforge.script-short.recovery.v1', JSON.stringify({
    section: 'export', voice: 'voice', text: 'A short script.', chosen: ['asset'], preview,
  })), take)
  let exportBody
  await page.route('**/api/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path === '/api/script-shorts/export/files/short.mp4/quality' && request.method() === 'POST') {
      return route.fulfill({ json: { checks: [{ label: 'Audio', state: 'warn', detail: 'Possible clipping' }] } })
    }
    if (path.endsWith('/drafts')) return route.fulfill({ json: { items: [] } })
    if (path.endsWith('/voices')) return route.fulfill({ json: { voices: [] } })
    if (path.endsWith('/caption-presets')) return route.fulfill({ json: { presets: [] } })
    if (path.endsWith('/preview-scene/0')) return route.fulfill({ contentType: 'video/mp4', body: 'scene' })
    if (path.endsWith('/preview-cut')) return route.fulfill({
      contentType: 'video/mp4', body: 'cut', headers: { 'X-Cut-Token': 'ready-cut', 'X-Scene-Boundaries': '0,5' },
    })
    if (path === '/api/script-shorts' && request.method() === 'POST') {
      exportBody = request.postDataJSON()
      return route.fulfill({ json: { id: 'export', title: 'Export complete', reused_cut: true } })
    }
    return route.fulfill({ json: { assets: [{ id: 'asset', name: 'Footage' }], items: [], music: [] } })
  })
  await page.goto('/tests/smoke.html?screen=video')
  await page.getByRole('button', { name: 'Preview this scene' }).click()
  await expect(page.getByRole('button', { name: 'Preview this scene' })).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Play full cut' }).click()
  await expect(page.getByText('Export can reuse the full-cut preview.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'Export short' }).click()
  await expect(page.getByRole('heading', { name: 'Export complete' })).toBeVisible()
  expect(exportBody.cut_token).toBe('ready-cut')
  const controls = page.getByRole('group', { name: 'Output controls' })
  await controls.getByText('Preview').click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.getByText('Close preview').click()
  await controls.getByText('Check quality').click()
  await expect(page.getByText(/Possible clipping/)).toBeVisible()
  await controls.getByText('Edit').click()
  await expect(page.getByPlaceholder(/paste.*script/i).first().or(page.locator('textarea[rows="7"]')).first()).toBeVisible()
})

test('Daily Dose groups extraction dates and keeps skipped options out of review', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const items = [['Sunday', '2026-12-06'], ['Monday', '2026-12-07'], ['Friday', '2026-12-11']]
    .map(([id, researched_at]) => ({ id, status: 'queued', ok: true, problems: [], files: [],
      item: { heading: id, researched_at, format: 'scene', panels: [], caption: {} } }))
  await page.route('**/api/daily-dose/*/review', route => route.fulfill({ json: { rows: [] } }))
  await page.route('**/api/daily-dose/Friday/review', route =>
    route.fulfill({ status: 503, json: { detail: 'Evidence unavailable' } }), { times: 1 })
  await page.route('**/api/daily-dose', route => route.fulfill({ json: { items, history: [], characters: [],
    series: { cast: ['munna'] }, cadence: { next: 'post_waiting' }, formats: { scene: 'Scene' } } }))
  await page.route('**/api/daily-dose/Friday', route => {
    items[2].status = route.request().postDataJSON().status
    return route.fulfill({ json: items[2] })
  })
  await page.goto('/tests/smoke.html?screen=daily')
  const review = page.locator('.dd-review')
  await expect(review.locator('.dd-week')).toHaveCount(2)
  await expect(review.locator('h3').first()).toHaveText('Friday')
  await review.locator('h3').first().click()
  await expect(review.getByRole('alert')).toContainText('Evidence unavailable')
  await review.getByRole('button', { name: 'Retry evidence' }).click()
  await expect(review.getByText('Facts beside their quotes · 0').first()).toBeVisible()
  await expect(review.getByText('Monday', { exact: true })).toBeHidden()
  await review.locator('.dd-day > summary').nth(1).click()
  await expect(review.getByText('Monday', { exact: true })).toBeVisible()
  await expect(review.getByText('Sunday', { exact: true })).toBeHidden()
  await review.locator('.dd-week > summary').last().click()
  await expect(review.getByText('Sunday', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Skip Friday' }).click()
  await expect(review.locator('h3')).toHaveText(['Monday', 'Sunday'])
  await page.reload()
  await expect(review.locator('h3')).toHaveText(['Monday', 'Sunday'])
  await page.getByText('Skipped archive · 1').click()
  await page.getByRole('button', { name: 'Bring back Friday' }).click()
  await expect(review.locator('h3').first()).toHaveText('Friday')
})
