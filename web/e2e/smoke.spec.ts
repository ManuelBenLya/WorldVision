import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

/** Console errors and uncaught exceptions of a page, checked at the end of each test. */
function collectErrors(page: Page): string[] {
  const errors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))
  return errors
}

// Every news type is shown by default (ADR-0011), the fixture's three stories included.
test('the map opens a story from the top stories list', async ({ page }) => {
  const errors = collectErrors(page)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'World events map' })).toBeVisible()
  await expect(page.locator('.story-map canvas')).toBeVisible()

  const first = page.locator('.top-stories button').first()
  const title = (await first.innerText()).split('·')[0]?.trim() ?? ''
  await first.click()
  await expect(page).toHaveURL(/[?&]story=[0-9a-f]{16}\b/)
  await expect(page.locator('.story-title')).toContainText(title.slice(0, 20))
  await expect(page.getByText(/Extracted CAMEO events/)).toBeVisible()
  // The first of the list is the most important story that matches the filters.
  const metrics = page.locator('.story-metrics')
  await expect(metrics).toContainText(/#1 of \d+/)
  await expect(metrics).toContainText('Outlets')
  await expect(metrics).toContainText(/wording/)
  // The globe marks the open story with a pulse (a DOM marker on its surface).
  await expect(page.locator('.story-map .ripple-selected')).toHaveCount(1)

  await page.getByRole('button', { name: 'Close' }).click()
  await expect(page).not.toHaveURL(/story=/)
  await expect(page.locator('.story-map .ripple-selected')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('the top ten under the map follows the filters and opens a story', async ({ page }) => {
  const errors = collectErrors(page)
  await page.goto('/')
  const section = page.getByRole('region', { name: /Top \d+ stories/ })
  const items = section.getByRole('listitem')
  await expect(items.first()).toBeVisible()
  expect(await items.count()).toBeLessThanOrEqual(10)
  // Both lists are the filtered stories by importance: they start with the same one.
  const firstSide = (await page.locator('.top-stories button').first().innerText()).split('\n')[0]
  await expect(items.first()).toContainText(firstSide?.trim().slice(0, 20) ?? '')
  await expect(items.first()).toContainText(/\d+ headlines? · \d+ outlets?/)

  // A search leaves only the stories whose headline matches.
  const title = (await section.locator('.top-ten-title').first().innerText()).trim()
  const word = title.split(/\s+/).find((w) => w.length > 5) ?? title
  await page.getByLabel('Search headlines').fill(word)
  await expect(page).toHaveURL(/[?&]q=/)
  for (const text of await section.locator('.top-ten-title').allInnerTexts()) {
    expect(text.toLowerCase()).toContain(word.toLowerCase())
  }

  await items.first().getByRole('button').click()
  await expect(page).toHaveURL(/[?&]story=[0-9a-f]{16}\b/)
  await expect(page.locator('.story-title')).toContainText(title.slice(0, 20))
  // The page scrolls up to the panel that opened it.
  await expect(page.locator('.story-title')).toBeInViewport()
  await expect(items.first().getByRole('button')).toHaveAttribute('aria-current', 'true')

  await page.getByLabel('Search headlines').fill('zzzz no such headline')
  await expect(section).toHaveCount(0)
  expect(errors).toEqual([])
})

// The fixture labels one story politics (Topics, the default view) and one conflict.
test('the legend follows the colour view', async ({ page }) => {
  const errors = collectErrors(page)
  await page.goto('/')
  const legend = page.getByRole('list', { name: 'Legend' })
  await expect(legend).toContainText('Politics')
  // No fixture story is global, so there is nothing for the global button to list.
  await expect(page.getByRole('button', { name: /Global stories/ })).toHaveCount(0)

  await page.getByRole('button', { name: 'Events' }).click()
  await expect(page).toHaveURL(/colour=events/)
  await expect(legend).not.toContainText('Politics')
  await expect(legend).toContainText('Other news types')
  expect(errors).toEqual([])
})

test('the legend folds and stays as the reader left it', async ({ page }) => {
  const errors = collectErrors(page)
  await page.goto('/')
  const button = page.getByRole('button', { name: 'Legend' })
  const legend = page.getByRole('list', { name: 'Legend' })
  await expect(legend).toBeVisible()
  await button.click()
  await expect(legend).toHaveCount(0)

  await page.reload()
  await expect(button).toHaveAttribute('aria-expanded', 'false')
  await button.click()
  await expect(legend).toContainText('Politics')
  expect(errors).toEqual([])
})

test('the reader picks the coloured types, with All and None', async ({ page }) => {
  const errors = collectErrors(page)
  await page.goto('/')
  const legend = page.getByRole('list', { name: 'Legend' })
  const picker = page.locator('.field', { hasText: 'Coloured types' })
  await expect(legend).toContainText('Politics')

  await picker.locator('summary').click()
  await picker.getByRole('button', { name: 'None' }).click()
  await expect(page).toHaveURL(/coloured=(&|$)/)
  await expect(legend).not.toContainText('Politics')

  await picker.getByRole('button', { name: 'All' }).click()
  await expect(legend).toContainText('Politics')
  await expect(legend).toContainText('Conflict')
  await expect(page).toHaveURL(/coloured=[a-z_,]*conflict/)
  expect(errors).toEqual([])
})

// The fixture groups two of its stories as one event (tests/fixtures/story_groups.csv).
test('a point that stands for several stories lists their other headlines', async ({ page }) => {
  const errors = collectErrors(page)
  await page.goto('/')
  const grouped = page.locator('.top-stories button', { hasText: '+1 related headline' })
  await expect(grouped).toHaveCount(1)
  await grouped.click()
  const related = page.locator('.story-related')
  await expect(related.locator('summary')).toHaveText('Related headlines (1)')
  await expect(related.getByRole('link')).toHaveText(/House to vote on a bill/)
  expect(errors).toEqual([])
})

test('map filters live in the URL and survive a reload', async ({ page }) => {
  const errors = collectErrors(page)
  await page.goto('/')
  await expect(page.locator('.top-stories button').first()).toBeVisible()

  await page.getByRole('button', { name: '7 days' }).click()
  await expect(page).toHaveURL(/window=7d/)
  await page.getByRole('button', { name: 'Density' }).click()
  await expect(page).toHaveURL(/view=density/)
  await page.getByLabel('Search headlines').fill('zzzz no such headline')
  await expect(page).toHaveURL(/q=zzzz/)
  await expect(page.getByText(/No story matches/)).toBeVisible()

  await page.reload()
  await expect(page.getByLabel('Search headlines')).toHaveValue('zzzz no such headline')
  await expect(page.getByRole('button', { name: '7 days' })).toHaveAttribute('aria-pressed', 'true')
  expect(errors).toEqual([])
})

test('the dashboard and the index page render', async ({ page }) => {
  const errors = collectErrors(page)
  await page.goto('/')
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard', level: 1 })).toBeVisible()
  await expect(page.locator('.plot svg').first()).toBeVisible()

  // One day of fixtures: the longer periods wait for more history.
  await expect(page.getByRole('button', { name: '90 days' })).toBeDisabled()
  await page.getByRole('button', { name: '1 day' }).click()
  await expect(page).toHaveURL(/period=1/)
  await page.getByRole('combobox', { name: 'News type' }).selectOption({ label: 'Politics' })
  await expect(page).toHaveURL(/type=politics/)
  await expect(page.getByRole('heading', { name: /politics stories/i }).first()).toBeVisible()

  await page.getByRole('link', { name: 'Instability index' }).click()
  await expect(page.getByRole('heading', { name: 'Instability index', level: 1 })).toBeVisible()
  await expect(page.getByText(/does not measure violence/)).toBeVisible()
  // One day of fixtures cannot be scored: the page says so instead of breaking.
  await expect(page.getByText(/No country has a score yet/)).toBeVisible()
  expect(errors).toEqual([])
})

// On a slow network a cached page renders before the manifest arrives.
for (const [path, heading, ready] of [
  ['/', 'World events map', 'Most covered now'],
  ['/dashboard', 'Dashboard', 'Stories by type'],
  ['/instability', 'Instability index', 'No country has a score yet'],
] as const) {
  test(`${path} waits for a slow manifest`, async ({ page }) => {
    const errors = collectErrors(page)
    let release = () => {}
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    await page.route('**/_manifest.json', async (route) => {
      await held
      await route.continue()
    })
    await page.goto(path)
    await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
    // The page's shape stands in for it, and a screen reader hears that it is loading.
    const skeleton = page.locator('.skeleton')
    await expect(skeleton).toBeVisible()
    await expect(skeleton.getByRole('status')).toHaveText(/^Loading/)
    release()
    await expect(page.getByText(ready).first()).toBeVisible()
    await expect(skeleton).toHaveCount(0)
    await expect(page.locator('.globe-preview')).toHaveCount(0)
    expect(errors).toEqual([])
  })
}

test('an unknown path shows the not-found page', async ({ page }) => {
  await page.goto('/no/such/page')
  await expect(page.getByRole('link', { name: /back to the map/i })).toBeVisible()
})

test.describe('for a reader in Tokyo', () => {
  test.use({ timezoneId: 'Asia/Tokyo' })

  test('the data’s time is the reader’s', async ({ page }) => {
    const answer = page.waitForResponse(/_manifest\.json/)
    await page.goto('/dashboard')
    const { data_until_utc } = (await (await answer).json()) as { data_until_utc: string }
    const tokyo = new Date(`${data_until_utc}Z`).toLocaleTimeString('en-GB', {
      timeZone: 'Asia/Tokyo',
      hour: '2-digit',
      minute: '2-digit',
    })
    await expect(page.getByText(/Data up to/)).toContainText(`, ${tokyo} GMT+9`)
  })
})
