import { expect, test } from '@playwright/test'

/** What a keyboard or a screen reader needs and a screenshot does not show. */

test('the skip link leads to the content', async ({ page }) => {
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { name: 'Dashboard', level: 1 })).toBeVisible()
  await page.keyboard.press('Tab')
  const skip = page.getByRole('link', { name: 'Skip to the content' })
  await expect(skip).toBeFocused()
  await expect(skip).toBeInViewport()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
})

test('a change of page renames the tab and moves the focus to the content', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveTitle('World events map · WorldVision')
  await page.getByRole('link', { name: 'Dashboard' }).click()
  await expect(page).toHaveTitle('Dashboard · WorldVision')
  await expect(page.getByRole('main')).toBeFocused()
  await page.goto('/no/such/page')
  await expect(page).toHaveTitle('Page not found · WorldVision')
})

test('a list of options says its value and closes with Escape or a click elsewhere', async ({
  page,
}) => {
  await page.goto('/')
  const field = page.locator('.field', { hasText: 'Countries' })
  const summary = field.locator('summary')
  const list = field.locator('.multiselect-panel')
  await expect(summary).toHaveAccessibleName('Countries All')

  await summary.focus()
  await page.keyboard.press('Enter')
  await expect(list).toBeVisible()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Escape')
  await expect(list).toBeHidden()
  await expect(summary).toBeFocused()

  await summary.click()
  await expect(list).toBeVisible()
  await page.getByRole('heading', { name: 'World events map' }).click()
  await expect(list).toBeHidden()
})

test('the focus follows a story opened from the list, and Escape closes it', async ({ page }) => {
  await page.goto('/')
  const first = page.locator('.top-stories button').first()
  await first.focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('.story-title')).toBeVisible()
  await expect(page.locator('.panel-scroll')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page).not.toHaveURL(/story=/)
  await expect(first).toBeVisible()
  await expect(page.locator('.panel-scroll')).toBeFocused()
})

test('the globe can be told to stay still, and remembers it', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Stop the globe from turning' }).click()
  await expect(page.getByRole('button', { name: 'Let the globe turn' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Let the globe turn' }).click()
  await expect(page.getByRole('button', { name: 'Stop the globe from turning' })).toBeVisible()
})

test('a chart is one image that says its figures', async ({ page }) => {
  await page.goto('/dashboard')
  await expect(page.getByRole('img', { name: /^Stories by news type: \S/ })).toBeVisible()
  await expect(page.locator('.plot svg g[aria-label]')).toHaveCount(0)
})
