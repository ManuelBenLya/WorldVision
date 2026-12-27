import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

/** The map on a phone (Chromium and WebKit): a globe that fills the screen, its panel in a
 *  sheet, the filters in a dialog, and a Back button that closes them one by one. */

const sheet = (page: Page) => page.locator('.sheet')
const stories = (page: Page) => page.locator('.sheet .top-ten-list button')
const back = (page: Page) =>
  page.evaluate(() => {
    history.back()
  })

async function openMap(page: Page, path = '/') {
  const errors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto(path)
  await expect(page.locator('.story-map canvas')).toBeVisible()
  await expect(sheet(page)).toBeVisible()
  return errors
}

/** Drags the sheet by its handle; a mouse sends the same pointer events as a finger. */
async function dragSheet(page: Page, dy: number) {
  const box = await page.locator('.sheet-handle').boundingBox()
  if (!box) throw new Error('no handle')
  const [x, y] = [box.x + 80, box.y + box.height / 2]
  await page.mouse.move(x, y)
  await page.mouse.down()
  for (let i = 1; i <= 8; i++) await page.mouse.move(x, y + (dy * i) / 8)
  // Resting before letting go: the nearest height, not a flick.
  await page.waitForTimeout(120)
  await page.mouse.up()
}

test('the globe fills the screen and the first story shows under it', async ({ page }) => {
  const errors = await openMap(page)
  const { width, height } = page.viewportSize() ?? { width: 0, height: 0 }
  const map = await page.locator('.story-map').boundingBox()
  expect(map?.y).toBeLessThan(60)
  expect(map?.width).toBe(width)
  expect(map?.height).toBeGreaterThan(height * 0.75)

  await expect(sheet(page)).toHaveAttribute('data-snap', 'peek')
  await expect(stories(page).first()).toBeInViewport()
  // The pages are at the bottom, within reach of a thumb.
  const nav = await page.getByRole('navigation', { name: 'Pages' }).boundingBox()
  expect(Math.round((nav?.y ?? 0) + (nav?.height ?? 0))).toBe(height)
  // The page itself never scrolls: a finger on the globe only turns it.
  const overflow = await page.evaluate(() => {
    const { scrollWidth, scrollHeight, clientWidth, clientHeight } = document.documentElement
    return [scrollWidth - clientWidth, scrollHeight - clientHeight]
  })
  expect(overflow).toEqual([0, 0])
  expect(errors).toEqual([])
})

test('a story opens over half the map, and Back closes it', async ({ page }) => {
  const errors = await openMap(page)
  await stories(page).first().tap()
  await expect(page).toHaveURL(/[?&]story=[0-9a-f]{16}\b/)
  await expect(sheet(page)).toHaveAttribute('data-snap', 'half')
  await expect(page.locator('.story-title')).toBeInViewport()

  await back(page)
  await expect(page).not.toHaveURL(/story=/)
  await expect(sheet(page)).toHaveAttribute('data-snap', 'peek')
  await expect(stories(page).first()).toBeVisible()

  // Closing it with its button leaves nothing behind for Back to undo.
  const entries = await page.evaluate(() => history.length)
  await stories(page).first().tap()
  await sheet(page).getByRole('button', { name: 'Close' }).first().tap()
  await expect(page).not.toHaveURL(/story=/)
  await stories(page).first().tap()
  await expect(page).toHaveURL(/story=/)
  expect(await page.evaluate(() => history.length)).toBe(entries)
  expect(errors).toEqual([])
})

test('a tap on a dot opens its story in the part of the map left free', async ({ page }) => {
  const errors = await openMap(page)
  await stories(page).first().tap()
  const pulse = page.locator('.story-map .ripple-selected')
  await expect(pulse).toHaveCount(1)
  const centre = async () => {
    const box = await pulse.boundingBox()
    return { x: (box?.x ?? 0) + (box?.width ?? 0) / 2, y: (box?.y ?? 0) + (box?.height ?? 0) / 2 }
  }
  // The camera brings the story to the middle of what the sheet leaves free.
  await expect
    .poll(async () => Math.abs((await centre()).x - (page.viewportSize()?.width ?? 0) / 2))
    .toBeLessThan(3)
  const top = (await sheet(page).boundingBox())?.y ?? 0
  await expect.poll(async () => (await centre()).y).toBeLessThan(top - 40)

  // Lower the sheet, close the story and tap where its dot is, a little off its centre.
  await dragSheet(page, 400)
  await expect(sheet(page)).toHaveAttribute('data-snap', 'peek')
  await page.waitForTimeout(600)
  const dot = await centre()
  await sheet(page).getByRole('button', { name: 'Close' }).first().tap()
  await expect(page).not.toHaveURL(/story=/)
  await page.touchscreen.tap(dot.x + 8, dot.y + 6)
  await expect(page).toHaveURL(/story=/)
  await expect(sheet(page)).toHaveAttribute('data-snap', 'half')
  // No hover tooltip under a finger.
  await expect(page.locator('.story-popup')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('the sheet moves by dragging its handle or with its button', async ({ page }) => {
  const errors = await openMap(page)
  const height = page.viewportSize()?.height ?? 0
  await dragSheet(page, -height * 0.3)
  await expect(sheet(page)).toHaveAttribute('data-snap', 'half')
  await dragSheet(page, -height * 0.35)
  await expect(sheet(page)).toHaveAttribute('data-snap', 'full')
  // At its highest the time window is still in reach.
  await page.getByRole('button', { name: '7 days' }).tap()
  await expect(page).toHaveURL(/window=7d/)

  await page.getByRole('button', { name: 'Lower the panel' }).tap()
  await expect(sheet(page)).toHaveAttribute('data-snap', 'peek')
  await page.getByRole('button', { name: 'Raise the panel' }).tap()
  await expect(sheet(page)).toHaveAttribute('data-snap', 'half')
  expect(errors).toEqual([])
})

test('the legend is folded at first and a tap opens it over the globe', async ({ page }) => {
  const errors = await openMap(page)
  const button = page.getByRole('button', { name: 'Legend' })
  await expect(button).toHaveAttribute('aria-expanded', 'false')
  const before = await button.boundingBox()
  await button.tap()
  await expect(page.getByRole('list', { name: 'Legend' })).toContainText('Politics')
  // It opens upwards: the same place closes it.
  expect((await button.boundingBox())?.y).toBeCloseTo(before?.y ?? 0, 0)
  await button.tap()
  await expect(page.getByRole('list', { name: 'Legend' })).toHaveCount(0)
  expect(errors).toEqual([])
})

test('the filters open full screen and stay when Back closes them', async ({ page }) => {
  const errors = await openMap(page)
  await page.getByRole('button', { name: 'Filters' }).tap()
  const dialog = page.getByRole('dialog', { name: 'Filters' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Events' }).tap()
  await expect(page).toHaveURL(/colour=events/)
  await back(page)
  await expect(dialog).toHaveCount(0)
  await expect(page).toHaveURL(/colour=events/)

  // A search still being typed when the button closes the dialog counts too.
  await page.getByRole('button', { name: 'Filters (1)' }).tap()
  await dialog.getByLabel('Search headlines').fill('zzzz no such headline')
  await dialog.getByRole('button', { name: /^Show/ }).tap()
  await expect(dialog).toHaveCount(0)
  await expect(page).toHaveURL(/q=zzzz/)
  await expect(page.getByText(/No story matches/)).toBeInViewport()

  await page.getByRole('button', { name: 'Filters (2)' }).tap()
  await dialog.getByRole('button', { name: 'Reset' }).tap()
  await expect(dialog.getByLabel('Search headlines')).toHaveValue('')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(page).not.toHaveURL(/q=|colour=/)
  await expect(stories(page).first()).toBeVisible()
  expect(errors).toEqual([])
})

test('Back goes from a cited story to the answer, and then to the map', async ({ page }) => {
  await page.route('**/api/quota', (route) =>
    route.fulfill({ json: { questions_left: 3, questions_per_day: 3, budget_left: true } }),
  )
  await openMap(page)
  await stories(page).first().tap()
  await expect(page).toHaveURL(/story=/)
  const story = {
    story_id: new URL(page.url()).searchParams.get('story') ?? '',
    title: 'A headline',
    other_titles: [],
    source_name: 'outlet',
    source_url: 'https://example.org/a',
    n_headlines: 1,
    news_type: 'politics',
    news_type_name: 'Politics',
    country_iso3: 'USA',
    country_name: 'United States',
    location_name: null,
    lat: 38.9,
    lon: -77.0,
    first_seen: '2026-12-01T21:00:00+00:00',
    last_seen: '2026-12-01T21:00:00+00:00',
  }
  const turn = {
    question: 'What happened today?',
    intro: '',
    points: [{ text: 'A story in the news.', story: 1 }],
    note: '',
    stories: [story],
  }
  await page.route('**/serving/ask/examples.json', (route) =>
    route.fulfill({
      json: {
        generated_at: '2026-12-02T04:10:00+00:00',
        data_until_utc: '2026-12-01T21:00:00',
        model: 'Kimi K3.1',
        examples: [{ id: 'world', turn }],
      },
    }),
  )
  await back(page)
  await expect(page).not.toHaveURL(/story=/)

  await page.getByRole('button', { name: /Ask the news/ }).tap()
  await expect(sheet(page)).toHaveAttribute('data-snap', 'full')
  await sheet(page).getByRole('button', { name: 'What happened today?' }).tap()
  await sheet(page).getByRole('button', { name: 'Story 1: show it on the map' }).tap()
  await expect(page).toHaveURL(/story=/)
  await expect(sheet(page)).toHaveAttribute('data-snap', 'half')
  await expect(page.locator('.story-map .ripple-focus')).toHaveCount(1)

  await back(page)
  await expect(sheet(page).getByText('A story in the news.')).toBeVisible()
  await expect(sheet(page)).toHaveAttribute('data-snap', 'full')
  await back(page)
  await expect(stories(page).first()).toBeVisible()
  await expect(sheet(page)).toHaveAttribute('data-snap', 'peek')
})

test('the wait and then the start of a long answer are in sight after asking', async ({ page }) => {
  await page.route('**/api/quota', (route) =>
    route.fulfill({ json: { questions_left: 3, questions_per_day: 3, budget_left: true } }),
  )
  const text = 'A point of the answer that takes at least two lines on the screen of a phone.'
  let answer = () => {}
  const written = new Promise<void>((resolve) => {
    answer = resolve
  })
  await page.route('**/api/ask', async (route) => {
    await written
    await route.fulfill({
      json: {
        conversation: 'a'.repeat(32),
        questions_left: 2,
        turn: {
          question: 'What happened in Spain this week?',
          intro: 'From the week’s headlines:',
          points: Array.from({ length: 12 }, () => ({ text, story: 1 })),
          note: '',
          stories: [],
        },
        model: 'Kimi K3.1',
        data_until_utc: null,
      },
    })
  })
  await openMap(page)
  await page.getByRole('button', { name: /Ask the news/ }).tap()
  await sheet(page).getByRole('textbox').fill('What happened in Spain this week?')
  await sheet(page).getByRole('button', { name: 'Ask', exact: true }).tap()
  await expect(sheet(page).locator('.ask-step')).toBeInViewport({ ratio: 1 })
  await expect(sheet(page).locator('.ask-progress')).toBeInViewport({ ratio: 1 })
  answer()
  await expect(sheet(page).locator('.ask-points li')).toHaveCount(12)
  await expect(sheet(page).locator('.ask-question')).toBeInViewport({ ratio: 1 })
})

test('on its side the panel stands next to the globe', async ({ page }) => {
  const { width, height } = page.viewportSize() ?? { width: 0, height: 0 }
  await page.setViewportSize({ width: height, height: Math.min(width, 390) })
  const errors = await openMap(page)
  const box = await sheet(page).boundingBox()
  expect(box?.x).toBeGreaterThan(height * 0.5)
  await stories(page).first().tap()
  await expect(page.locator('.story-title')).toBeInViewport()
  await expect(page.locator('.story-map .ripple-selected')).toBeInViewport()
  expect(errors).toEqual([])
})
