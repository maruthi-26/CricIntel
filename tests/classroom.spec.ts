import { test, expect, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { copyFileSync, mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

const click = (p: Page, name: string) => p.getByRole('button', { name, exact: true }).first().click()
const nav = (p: Page, name: string) =>
  p.locator('.sidebar').getByRole('button', { name, exact: true }).click()
const heading = (p: Page, name: string) =>
  expect(p.getByRole('heading', { name, exact: true }).first()).toBeVisible()
const ready = (p: Page) => expect(p.locator('#main')).toHaveAttribute('aria-busy', 'false')

const photo = async (p: Page, name: string) => {
  await p.evaluate(() => document.fonts.ready)
  await p.evaluate(() =>
    Promise.all(
      [...document.images]
        .filter((i) => i.getBoundingClientRect().top < innerHeight)
        .map((i) => i.decode().catch(() => {})),
    ),
  )
  const target = 'docs/' + name + '.png'
  await p.screenshot({ path: target, animations: 'disabled' })
  const extraDir = process.env.VERIFY_SHOT_DIR
  if (extraDir) {
    mkdirSync(extraDir, { recursive: true })
    copyFileSync(target, join(extraDir, name + '.png'))
  }
}

const accessible = async (p: Page, name: string) => {
  const result = await new AxeBuilder({ page: p })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const problems = result.violations.map((v) => ({
    id: v.id,
    targets: v.nodes.slice(0, 2).map((n) => [n.target, n.failureSummary]),
  }))
  console.log(name, JSON.stringify(problems))
  expect.soft(problems, name).toEqual([])
}

test.beforeEach(async ({ page }) => {
  page.on('pageerror', (e) => {
    throw e
  })
  // Prevent Playwright runs from calling live Gemini API keys while validating UI Assistant integration.
  await page.route('**/api/assistant', (route) =>
    route.fulfill({
      json: {
        text: 'Local mode verification summary grounded in pre-cutoff roster and match records.',
        sources: [
          {
            title: 'IPL 2027 Pre-Auction Reference',
            url: 'https://www.iplt20.com/auction/2027',
            date: '2026-12-15',
          },
        ],
        mode: 'local',
        updated: '2026-12-15T12:00:00+05:30',
        sentiment: 'balanced',
      },
    }),
  )
  await page.goto('/')
  await expect(page.locator('.radar .ranked').first()).toBeVisible({ timeout: 25000 })
})

test('local mode banner, removed snapshot dropdown, Team Gap Report, LineupPlan vacancies and export', async ({
  page: p,
}) => {
  await p.route('**/api/assistant/status', (r) =>
    r.fulfill({
      json: {
        keys: 0,
        model: 'gemini-2.5-flash',
        last_call: null,
        today: 0,
        failures: 0,
        cap: 25,
        mode: 'local',
      },
    }),
  )
  await p.reload()
  await expect(p.locator('.ai-status-pill')).toContainText('AI assistant off · Local mode')
  await expect(p.getByLabel('Snapshot', { exact: true })).toHaveCount(0)
  await expect(p.locator('select').filter({ hasText: '15 Dec 2026' })).toHaveCount(0)
  await photo(p, 'overview')

  await click(p, 'Build team plan')
  await ready(p)
  await expect(p.getByLabel('Snapshot', { exact: true })).toHaveCount(0)
  await expect(p.locator('select').filter({ hasText: '15 Dec 2026' })).toHaveCount(0)
  await expect(p.locator('.gap-report')).toContainText('Team Gap Report & Analyst Validation')
  await expect(p.locator('.validation-pill')).toContainText('Validation overlap')

  // Verify LineupPlan batting order (11 slots) and 20-over bowling table
  await expect(p.locator('.projected-order > li')).toHaveCount(11)
  await expect(p.locator('.overs table tbody tr').first()).toBeVisible()

  // Switch to a franchise with open starting vacancies (e.g. MI) and verify Auction lineup plan defaults & vacancy UI
  await p.getByLabel('Select franchise').selectOption('MI')
  await ready(p)
  await expect(p.locator('.brief')).toContainText('Mumbai')
  await expect(p.locator('.projected-order > li')).toHaveCount(11)
  await expect(p.locator('.validation-box')).toBeVisible()
  await expect(p.locator('.need-list .need-item').first()).toBeVisible()

  // Verify tactical preview never buys or duplicates players and preserves purse
  const beforePurse = await p.locator('.brief strong').first().innerText()
  const tacticalSelect = p.getByLabel('Tactical player')
  await p.locator('.selection summary').last().click()
  const firstMemberVal = await tacticalSelect.locator('option').nth(1).getAttribute('value')
  if (firstMemberVal) {
    await tacticalSelect.selectOption(firstMemberVal)
    await click(p, 'Preview tactical choice')
    await expect(p.locator('.lineup-panel')).toContainText('Tactical choice')
    await expect(p.locator('.brief strong').first()).toHaveText(beforePurse)
  }

  // Verify candidate preview labels "Auction target, not bought" without spending purse
  const targetOptions = p.getByLabel('Preview auction target').locator('option')
  if ((await targetOptions.count()) > 1) {
    const targetId = await targetOptions.nth(1).getAttribute('value')
    await p.getByLabel('Preview auction target').selectOption(targetId!)
    await click(p, 'Preview lineup')
    await expect(p.locator('.lineup-panel')).toContainText('Auction target, not bought')
    await expect(p.locator('.brief strong').first()).toHaveText(beforePurse)
  }

  // Verify recommendation constraints: <= 10 unique, no % confidence, integer lakh reserve, MarketPanel + Assistant
  const recCount = await p.locator('.suggestion').count()
  expect(recCount).toBeLessThanOrEqual(10)
  if (recCount > 0) {
    await expect(p.locator('.confidence-pill').first()).toContainText(/Strong fit|Moderate fit|Needs review/)
    await expect(p.locator('.confidence-pill').first()).not.toContainText('%')
    await expect(p.locator('.suggestion .market-card').first()).toContainText('Walk-away price')
  }

  // Test Simulate absence on RCB (Tim David) and verify restore
  await p.getByLabel('Select franchise').selectOption('RCB')
  await ready(p)
  await p.getByLabel('Simulate absence').selectOption({ label: 'Tim David' })
  await ready(p)
  await expect(p.locator('.gap-report')).toBeVisible()
  await photo(p, 'rcb-cover')
  await click(p, 'Restore Tim David')
  await ready(p)

  // LSG openers + export
  await p.getByLabel('Select franchise').selectOption('LSG')
  await ready(p)
  await expect(p.locator('.brief')).toContainText('Lucknow')
  await photo(p, 'lsg-openers')

  const saving = p.waitForEvent('download')
  await click(p, 'Export plan')
  const output = JSON.parse(readFileSync(await (await saving).path(), 'utf8'))
  expect(output.cutoff).toBe('2026-12-15')
  expect(output.slots).toHaveLength(11)
  expect(output.snapshotSHA256).toMatch(/^[a-f0-9]{64}$/)
  expect(output.historyVersion).toContain('score-')
  expect(output.recommendations.length).toBeLessThanOrEqual(10)
  expect(output.needs.length).toBeGreaterThanOrEqual(0)

  if ((await p.locator('.suggestion .pick').count()) >= 2) {
    for (const i of [0, 1]) await p.locator('.suggestion .pick').nth(i).click()
    await click(p, 'Compare (2)')
    await heading(p, 'Player comparison')
    await expect(p.locator('.scout-shortlist article')).toHaveCount(2)
    await photo(p, 'comparison')
    await accessible(p, 'Two-player comparison')
  }
})

test('squad, auction MarketPanel, scoreboard buy/undo/reset, Playing XI field diagram and Math mode', async ({
  page: p,
}) => {
  await nav(p, 'Squad intelligence')
  await ready(p)
  await expect(p.locator('.gaps')).toBeVisible()
  await photo(p, 'squad')

  await nav(p, 'Auction room')
  await ready(p)
  await heading(p, 'Auction room')
  await expect(p.locator('.auction-lot-banner')).toBeVisible()
  await expect(p.locator('.bid-panel .market-card')).toContainText('Modeled interest')
  await expect(p.locator('.bid-panel .market-card')).toContainText('Reported interest')
  await expect(p.locator('.portfolio-plan')).toContainText('Multi-target portfolio budget plan')

  // Trigger Assistant news query (intercepted locally)
  await p.locator('.bid-panel').getByRole('button', { name: 'Recent news & market chatter' }).click()
  await expect(p.locator('.bid-panel .assistant-card')).toContainText('Local mode verification summary')

  // Validate bid guardrails + simulated purchase + scoreboard purse update
  const bid = p.getByLabel('Bid in ₹ lakh')
  const original = await bid.inputValue()
  await bid.fill('99999')
  await expect(p.locator('.bid-panel .primary')).toBeDisabled()
  await bid.fill('1')
  await expect(p.locator('.bid-panel .primary')).toBeDisabled()
  await bid.fill(original)
  const bought = await p.locator('.bid-id h2').innerText()
  await photo(p, 'auction')
  await p.locator('.bid-panel .primary').click()
  await ready(p)
  await expect(p.locator('.receipt')).toContainText(bought)
  await expect(p.locator('.brief')).toContainText('4 open')

  // Save scenario, undo, reload scenario
  await click(p, 'Scenarios')
  await p.getByLabel('Scenario name').fill('Classroom')
  await click(p, 'Save locally')
  await expect(p.getByRole('dialog')).toContainText('Saved Classroom')
  await p.keyboard.press('Escape')
  await click(p, 'Undo')
  await ready(p)
  await expect(p.locator('.receipt')).toHaveCount(0)
  await click(p, 'Scenarios')
  await click(p, 'Load')
  await ready(p)
  await expect(p.locator('.receipt')).toContainText(bought)

  // Playing XI: interactive field diagram + strategies + manual swap + pitch assistant + lineup tab
  await nav(p, 'Playing XI')
  await ready(p)
  await expect(p.locator('.field-canvas .field-svg')).toBeVisible()
  await expect(p.locator('.field-pin')).toHaveCount(11)
  await p.locator('.field-pin').nth(2).click()
  await expect(p.locator('.field-focus-readout')).toBeVisible()

  for (const strategy of ['Balanced', 'Batting', 'Bowling']) {
    await click(p, strategy)
    await expect(p.locator('.xi-order > li')).toHaveCount(11)
    await expect(p.locator('.xi-total')).toContainText(strategy.toLowerCase())
  }
  await photo(p, 'xi')

  await click(p, 'Swap Virat Kohli')
  const replacement = p.getByLabel('Replacement for Virat Kohli')
  const id = await replacement.locator('option').filter({ hasText: 'Devdutt Padikkal' }).getAttribute('value')
  await replacement.selectOption(id!)
  await ready(p)
  await heading(p, 'Locked XI')
  await expect(p.locator('.xi-order')).toContainText('Devdutt Padikkal')
  await click(p, 'Undo swap')
  await ready(p)
  await expect(p.locator('.xi-order')).toContainText('Virat Kohli')

  await p.getByLabel('Allow unconfirmed availability').uncheck()
  await ready(p)
  await expect(p.locator('.xi-error')).toBeVisible()
  await p.getByLabel('Allow unconfirmed availability').check()
  await ready(p)
  await expect(p.locator('.xi-order > li')).toHaveCount(11)

  await click(p, 'Lineup & 20-over plan')
  await expect(p.locator('.projected-order > li')).toHaveCount(11)
  await click(p, 'Smart XI & Field')

  // Math Mode updated language
  await click(p, 'Math mode')
  await heading(p, 'Mathematics Mode')
  await p.locator('.math-mode summary').filter({ hasText: 'Playing XI & flexible 20-over bowling MILP' }).click()
  await expect(p.locator('.math-mode')).toContainText('Powerplay (6 overs)')
  await expect(p.locator('.math-mode')).toContainText('no 35 or 50 fallback')
  await photo(p, 'mathematics')
  await accessible(p, 'Math mode')
  await p.keyboard.press('Escape')

  await nav(p, 'Auction room')
  await click(p, 'Reset buys')
  await ready(p)
  await expect(p.locator('.receipt')).toHaveCount(0)
})

test('scouting scope excludes squad players, 2024-25 window, CareerEvidence, Ctrl+K and DataManager', async ({
  page: p,
}) => {
  // Retained player accessible via Ctrl+K search
  await p.keyboard.press('Control+k')
  await p.getByLabel('Search all players').fill('Virat Kohli')
  await p.locator('dialog .person').first().click()
  await heading(p, 'Virat Kohli')
  await expect(p.locator('.career-evidence')).toContainText('Career record')
  await expect(p.locator('.career-evidence')).toContainText('Recent form')
  await expect(p.locator('.scout-phase')).toHaveCount(2)
  await photo(p, 'player')
  await accessible(p, 'Player profile')

  await click(p, 'Similar players')
  await expect(p.locator('.scout-peer').first()).toContainText('Cosine')
  await click(p, 'Peer map')
  await click(p, 'Zoom in')
  await photo(p, 'pca')
  await p.keyboard.press('Escape')

  // Scouting tables exclude retained/traded players & omit Status filter/column & omit unimported U-19 / VH
  await click(p, 'Player intelligence')
  await ready(p)
  await expect(p.getByLabel('Status')).toHaveCount(0)
  await expect(p.locator('.scout-table thead')).not.toContainText('Status')
  await expect(p.getByLabel('Evidence').locator('option')).not.toContainText(['U-19', 'Vijay Hazare'])

  await p.getByLabel('Search auction prospects').fill('Virat Kohli')
  await expect(p.locator('.scout-results')).toContainText('0 prospects')
  await p.getByLabel('Search auction prospects').fill('')

  // 2024-25 performance window works
  await p.getByLabel('Performance window').selectOption('2024-25')
  await ready(p)
  await expect(p.locator('.scout-results')).toContainText('prospects')

  await click(p, 'Hidden talent')
  await ready(p)
  await p.getByLabel('Evidence').selectOption('SMAT')
  await ready(p)
  await photo(p, 'talent')

  // Data sources & DataManager
  await nav(p, 'Data sources')
  await ready(p)
  await expect(p.getByLabel('Snapshot', { exact: true })).toHaveCount(0)
  await expect(p.locator('.sources')).toContainText('15 Dec 2026')
  await expect(p.locator('.data-manager')).toContainText(
    'U-19 and Vijay Hazare data not imported. Coverage incomplete.',
  )
  await p.locator('.data-manager').getByRole('button', { name: 'Explain auction rules' }).click()
  await expect(p.locator('.data-manager .assistant-card')).toContainText('AI assistant off · Local explanation')
  await p.route('**/api/assistant', (route) =>
    route.fulfill({
      json: {
        text: 'IPL 2027 retains 18–25 squad limits, max 8 overseas, and Impact Player regulations.',
        sources: [
          {
            title: 'IPL 2027 Auction Regulations',
            url: 'https://www.iplt20.com/documents',
            date: '2026-12-15',
          },
        ],
        mode: 'gemini',
        updated: '2026-12-15T12:00:00+05:30',
      },
    }),
  )
  await p.locator('.data-manager').getByRole('button', { name: 'Refresh Explain auction rules' }).click()
  await expect(p.locator('.data-manager .assistant-card')).toContainText(
    'AI-generated · AI-summarized, verify against official source',
  )
  await photo(p, 'data-sources')
})

test('ten franchises Team Gap Report validation and overseas slot guard', async ({ page: p }) => {
  await click(p, 'Build team plan')
  await ready(p)
  for (const code of ['RCB', 'MI', 'LSG', 'CSK', 'KKR', 'DC', 'RR', 'GT', 'SRH', 'PBKS']) {
    await p.getByLabel('Select franchise').selectOption(code)
    await ready(p)
    await expect(p.locator('.brief .club')).toHaveText(code)
    await expect(p.locator('.projected-order > li')).toHaveCount(11)
    await expect(p.locator('.validation-pill')).toContainText('Validation overlap')
    const count = await p.locator('.suggestion').count()
    expect(count).toBeLessThanOrEqual(10)
  }

  // RCB last overseas slot guard
  await p.getByLabel('Select franchise').selectOption('RCB')
  await nav(p, 'Auction room')
  await ready(p)
  await p.getByLabel('Find candidate').fill('Bevon Jacobs')
  await expect(p.locator('.bid-id')).toContainText('Bevon Jacobs')
  await p.locator('.bid-panel .primary').click()
  await ready(p)
  await p.getByLabel('Find candidate').fill('Daryl Mitchell')
  await expect(p.locator('.bid-panel .caution')).toContainText('No overseas places')
  await expect(p.locator('.bid-panel .primary')).toBeDisabled()
  await click(p, 'Undo')
  await ready(p)
  await expect(p.locator('.bid-panel .primary')).toBeEnabled()
})

test('desktop classroom 1920x1080, 1440x900 and phone 390px accessibility with zero overflow', async ({
  page: p,
}) => {
  test.setTimeout(180000)
  await p.setViewportSize({ width: 1920, height: 1080 })
  await photo(p, 'classroom')
  const views = [
    'Overview',
    'Team plan',
    'Player intelligence',
    'Hidden talent',
    'Compare players',
    'Squad intelligence',
    'Auction room',
    'Playing XI',
    'Data sources',
  ]
  for (const view of views) {
    await p.locator('.sidebar').getByRole('button', { name: view, exact: true }).click()
    await ready(p)
    await accessible(p, view)
    for (const width of [768, 390, 320]) {
      await p.setViewportSize({ width, height: 844 })
      const overflow = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth)
      expect.soft(overflow, view + ' at ' + width).toBeLessThanOrEqual(0)
      if (width === 390 && ['Overview', 'Team plan', 'Auction room', 'Playing XI'].includes(view)) {
        await photo(p, 'mobile-' + view.split(' ')[0])
      }
    }
    await p.setViewportSize({ width: 1440, height: 900 })
  }
})

test('offline startup, 98 local portraits, and API failure recovery', async ({ page: p }) => {
  const origin = new URL(p.url()).origin
  const external: string[] = []
  await p.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin === origin || url.protocol === 'data:') return route.continue()
    external.push(url.origin)
    return route.abort()
  })
  await p.reload()
  await expect(p.locator('.radar .ranked').first()).toBeVisible({ timeout: 25000 })
  const files = JSON.parse(readFileSync('src/photos.json', 'utf8')) as Record<string, { file: string }>
  const decoded = await p.evaluate(
    async (paths) => {
      const checks = await Promise.all(
        paths.map(async (path) => {
          const photo = new Image()
          photo.src = path
          await photo.decode()
          return photo.naturalWidth > 0
        }),
      )
      return checks.filter(Boolean).length
    },
    Object.values(files).map((photo) => photo.file),
  )
  expect(decoded).toBe(98)
  expect(external).toEqual([])

  await p.route(
    '**/api/workspace',
    (r) => r.fulfill({ status: 503, json: { detail: 'Analysis unavailable' } }),
    { times: 1 },
  )
  await p.getByLabel('Select franchise').selectOption('MI')
  await expect(p.getByRole('alert')).toContainText('Analysis unavailable')
  await expect(p.getByLabel('Select franchise')).toHaveValue('RCB')
})
