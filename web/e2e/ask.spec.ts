import { expect, test } from '@playwright/test'

/**
 * The news chat (ADR-0014) with its API mocked: the export the tests run on has no
 * function behind /api. The answers cite a story of the fixture export, so opening a
 * citation loads its real details.
 */
test('the chat opens an example, flies to a cited story and answers a follow-up', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))

  // A story of the export, from the top stories list.
  await page.goto('/')
  await page.locator('.top-stories button').first().click()
  await expect(page).toHaveURL(/[?&]story=[0-9a-f]{16}\b/)
  const storyId = new URL(page.url()).searchParams.get('story') ?? ''
  const title = (await page.locator('.story-title').innerText()).trim()
  await page.getByRole('button', { name: 'Close' }).click()

  const story = {
    story_id: storyId,
    title,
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
  const turn = (question: string, text: string) => ({
    question,
    intro: 'From the week’s headlines:',
    points: [{ text, story: 1 }],
    note: '',
    stories: [story],
  })
  await page.route('**/serving/ask/examples.json', (route) =>
    route.fulfill({
      json: {
        generated_at: '2026-12-02T04:10:00+00:00',
        data_until_utc: '2026-12-01T21:00:00',
        model: 'Kimi K3.1',
        examples: [{ id: 'world', turn: turn('What happened today?', 'A story in the news.') }],
      },
    }),
  )
  await page.route('**/api/quota', (route) =>
    route.fulfill({ json: { questions_left: 3, questions_per_day: 3, budget_left: true } }),
  )
  let asked: Record<string, unknown> | null = null
  let answer = () => {}
  const written = new Promise<void>((resolve) => {
    answer = resolve
  })
  await page.route('**/api/ask', async (route) => {
    const request = route.request()
    expect(request.headers()['x-amz-content-sha256']).toMatch(/^[0-9a-f]{64}$/)
    expect(request.headers()['x-visitor-id']).toMatch(/^[0-9a-f]{32}$/)
    asked = request.postDataJSON() as Record<string, unknown>
    await written
    await route.fulfill({
      json: {
        conversation: 'a'.repeat(32),
        questions_left: 2,
        turn: turn('And then?', 'The follow-up rests on the same story.'),
        model: 'Kimi K3.1',
        data_until_utc: '2026-12-01T21:00:00',
      },
    })
  })

  await page.getByRole('button', { name: /Ask the news/ }).click()
  const panel = page.getByRole('region', { name: 'Ask the news' })
  await panel.getByRole('button', { name: 'What happened today?' }).click()
  await expect(panel.getByText('A story in the news.')).toBeVisible()
  // The answer's story is numbered on the globe.
  await expect(page.locator('.story-map .cite-marker')).toHaveText(['1'])

  // A citation opens the story and marks it with the wider pulse; back leads to the answer.
  await panel.getByRole('button', { name: 'Story 1: show it on the map' }).click()
  await expect(page).toHaveURL(new RegExp(`story=${storyId}`))
  await expect(page.locator('.story-title')).toContainText(title.slice(0, 20))
  await expect(page.locator('.story-map .ripple-focus')).toHaveCount(1)
  await page.getByRole('button', { name: 'Back to the answer' }).first().click()
  await expect(page).not.toHaveURL(/story=/)
  await expect(panel.getByText('A story in the news.')).toBeVisible()

  // A follow-up continues from the example.
  await panel.getByRole('textbox').fill('And then?')
  await panel.getByRole('button', { name: 'Ask', exact: true }).click()

  // The wait: the step, the bar and a headline of the map to read, which does not lose it.
  const wait = panel.locator('.ask-wait')
  await expect(wait.getByText('And then?')).toBeVisible()
  await expect(wait.getByText('Understanding your question')).toBeVisible()
  await expect(wait.locator('.ask-progress')).toBeVisible()
  await wait.getByRole('button').click()
  await expect(page.locator('.story-title')).toBeVisible()
  await page.getByRole('button', { name: 'Back to the chat' }).click()
  await expect(wait).toBeVisible()
  answer()
  await expect(panel.getByText('The follow-up rests on the same story.')).toBeVisible()
  await expect(wait).toHaveCount(0)
  expect(asked).toEqual({ question: 'And then?', example: 'world' })
  await expect(panel.getByText(/2 of 3 questions left today/)).toBeVisible()
  expect(errors).toEqual([])
})
