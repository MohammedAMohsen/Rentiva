// NODE_PATH=<directory containing playwright-core> node --test tests/notification-spacing.cjs
const { test } = require('node:test')
const assert = require('node:assert/strict')
const { chromium } = require('playwright-core')

const origin = 'http://localhost:8042'

async function checkSpacing(page, selector) {
  await page.locator(selector).first().waitFor()
  await page.evaluate(() => document.fonts.ready)
  const gaps = await page.locator(selector).evaluateAll(messages => messages.flatMap(message => {
    const bounds = message.getBoundingClientRect()
    const container = message.parentElement
    const result = []
    for (const sibling of container.children) {
      if (sibling === message || !sibling.getClientRects().length) continue
      const other = sibling.getBoundingClientRect()
      if (!other.width || !other.height || other.left >= bounds.right || other.right <= bounds.left) continue
      result.push(Math.max(bounds.top - other.bottom, other.top - bounds.bottom))
    }
    return result
  }))
  assert.ok(gaps.length > 0 && gaps.every(gap => gap >= 8), selector + ' ' + JSON.stringify(gaps))
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
}

for (const [locale, width] of [['ar', 360], ['ar', 1440], ['en', 320], ['en', 1280]]) {
  test(`Inline notifications · ${locale} · ${width}px`, { timeout: 45000 }, async t => {
    const browser = await chromium.launch({ channel: 'chrome' })
    t.after(() => browser.close())
    const page = await browser.newPage({ viewport: { width, height: 850 } })
    page.setDefaultTimeout(9000)
    await page.addInitScript(language => localStorage.setItem('rentiva.locale', language), locale)
    const cart = {
      revision: 1, start_date: null, end_date: null, merges: [], merge_count: 0,
      next_merge_page: null, preview: null,
      lines: [{
        id: '41cb4091-6ac1-4f7f-92e8-39432c220021', model: 'camera', package: null, package_version: null,
        quantity: 1, excluded_optional: [], labels: { ar: 'كاميرا', en: 'Camera' }, components: [],
      }],
    }
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin !== origin) return route.abort()
      if (!url.pathname.startsWith('/api/')) return route.continue()
      if (url.pathname === '/api/v1/cart/') {
        if (route.request().method() === 'PATCH') {
          cart.lines = []
          cart.revision++
        }
        return route.fulfill({ json: cart })
      }
      if (url.pathname.includes('/auth/csrf/')) return route.fulfill({ json: { csrfToken: 'test' } })
      if (url.pathname.includes('/auth/')) return route.fulfill({ status: 401, json: {} })
      return route.fulfill({ json: { count: 0, results: [] } })
    })

    await page.goto(origin + '/cart')
    const clear = page.locator('.cart-clear-all')
    await clear.waitFor()
    const feedback = page.locator('.cart-feedback')
    assert.equal(await feedback.evaluate(el => el.getBoundingClientRect().height), 0)
    await clear.click()
    await page.locator('dialog .confirmation-danger').click()
    const panel = page.locator('.rental-empty')
    await panel.waitFor()
    const notice = feedback.locator('.status-message')
    await notice.waitFor()
    const gap = async () => (await panel.boundingBox()).y - await feedback.evaluate(el => el.getBoundingClientRect().bottom)
    assert.ok(await gap() >= 12)
    assert.equal(await notice.getAttribute('role'), 'status')
    await feedback.evaluate(root => {
      root.appendChild(root.querySelector('.status-message').cloneNode(true))
      root.querySelector('p').textContent = 'Checking availability'
    })
    await checkSpacing(page, '.cart-feedback .status-message')
    assert.ok(await gap() >= 12)

    await page.goto(origin + '/login?next=cart')
    await checkSpacing(page, '.auth-card .account-message')
    await page.locator('form input[type=email]').first().fill('spacing@example.invalid')
    await page.locator('form input[type=password]').first().fill('synthetic-only')
    await page.locator('form button[type=submit]').first().click()
    await checkSpacing(page, '.account-form .status-message')
    await page.goto(origin + '/activate/test/expired-test')
    await checkSpacing(page, '.auth-card > .status-message')

    await page.evaluate(() => localStorage.setItem('rentiva.browser-session', 'synthetic'))
    await page.route('**/api/v1/auth/jwt/refresh/', r => r.fulfill({ status: 503, json: {} }))
    await page.goto(origin + '/account/wallet')
    await checkSpacing(page, '.money-card .status-message')
    await page.locator('.money-card button').waitFor()

    await page.goto(origin + '/account/bookings')
    await checkSpacing(page, '.booking-page .fetch-state')
    await page.goto(origin + '/staff')
    await checkSpacing(page, '.staff-notice .status-message')
  })
}
