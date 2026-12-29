// Run against the isolated Vite preview with playwright-core on NODE_PATH.
const { test } = require('node:test')
const assert = require('node:assert/strict')
const { chromium } = require('playwright-core')
const origin = 'http://localhost:8042'
const api = origin + '/api/v1/'
const id = '12345678-1234-1234-1234-123456789abc'
const booking = { booking_id: id, state: 'confirmed', revision: 1, at_risk: true,
  pickup_at: '2026-12-28T07:00:00Z', due_at: '2026-12-29T12:00:00Z' }
const list = results => ({ results, count: results.length, next: null, previous: null })

for (const locale of ['ar', 'en']) {
  test('Operations · ' + locale, { timeout: 90000 }, async t => {
    const browser = await chromium.launch({ channel: 'chrome' })
    t.after(() => browser.close())
    const page = await browser.newPage({ viewport: { width: locale === 'ar' ? 1366 : 360, height: 900 }, timezoneId: 'America/Los_Angeles' })
    await page.addInitScript(lang => {
      localStorage.setItem('rentiva.browser-session', 'synthetic')
      localStorage.setItem('rentiva.locale', lang)
    }, locale)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    let grants = ['operations']
    let issued = 0
    let reductions = 0
    let key
    const reads = []
    await page.route('**/*', route => {
      const url = route.request().url()
      if (!url.startsWith(origin + '/')) return route.abort()
      if (!url.startsWith(api)) return route.continue()
      const path = url.slice(api.length)
      const reply = json => route.fulfill({ json })
      if (path.startsWith('staff/')) reads.push(path)
      switch (path.split('?')[0]) {
        case 'auth/csrf/': return reply({ csrfToken: 'test' })
        case 'auth/jwt/refresh/': return reply({ access: 'test' })
        case 'auth/users/me/': return reply({ id: 318 })
        case 'profile/me/': return reply({ preferred_language: locale, theme: locale === 'en' ? 'dark' : 'light' })
        case 'staff/me/': return reply({ grants })
        case 'staff/verification/': return reply({ state: 'ready', origin, expires_at: new Date(Date.now() + 600000).toISOString() })
        case 'headquarters/': return reply({ hours: { timezone: 'Asia/Gaza' } })
        case 'staff/today/':
        case 'staff/bookings/': return reply(list([booking]))
        case 'staff/calendar/': return reply(list([]))
        case 'staff/bookings/' + id + '/': return reply({ ...booking, recipient_name: 'Test recipient', slots: [
          { model_id: 9, line_key: id, requires_pickup_id: true },
          { model_id: 9, line_key: id, requires_pickup_id: true },
        ], items: [{ model_id: 9, model: 'camera', quantity: 2, essential: true }] })
        case 'staff/bookings/' + id + '/inability/':
          reductions++
          key = route.request().headers()['idempotency-key']
          assert(key)
          assert.deepEqual(route.request().postDataJSON(), {
            revision: 1, quantities: [{ line_key: id, quantity: 0 }], reason: 'Unavailable', purpose_lost: false,
          })
          return route.abort()
        case 'operations/' + key + '/':
          assert(path.endsWith('?action=company_inability'))
          return reply({ booking_id: id, revision: 2, difference: { base_revision: 1,
            wallet_credit_minor: '500', currency: 'USD', currency_exponent: 2 } })
        case 'catalog/': return reply(list([{ slug: 'camera', names: { en: 'Camera', ar: 'كاميرا' } }]))
        case 'staff/quotes/':
          issued++
          assert.deepEqual(route.request().postDataJSON(), {
            customer_id: 47, start_date: '2026-12-28', end_date: '2026-12-29',
            lines: [{ model: 'camera', quantity: 1 }], agreement: { kind: 'personal' },
          })
          return reply({ quote_id: id, expires_at: '2026-12-28T07:00:00Z' })
        default: return route.fulfill({ status: 404, json: {} })
      }
    })
    page.setDefaultTimeout(17000)
    const fit = async () => assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    const open = async tab => page.locator('.ops > nav a[href="/staff/' + tab + '"]').click()
    const start = performance.now()
    await page.goto(origin + '/staff/today')
    await page.locator('.ops-risk').waitFor()
    t.diagnostic('Today (ms) ' + Math.round(performance.now() - start))
    await fit()
    assert.equal(await page.locator('.ops-period time').first().getAttribute('datetime'), booking.pickup_at)
    await page.locator('.ops-row').click()
    await page.getByText('Test recipient').waitFor()
    await fit()
    await page.locator('.ops-card summary').click()
    await page.locator('.ops-adjust input[type=number]').fill('0')
    await page.locator('[name=reason]').fill('Unavailable')
    await page.locator('.ops-adjust button').click()
    await page.locator('.ops-adjust [role=alert]').waitFor()
    assert.equal(reductions, 0)
    await page.locator('.ops-adjust button').click()
    await page.locator('details.ops-card > button').click()
    await page.locator('.ops-card[role=status]').waitFor()
    assert.equal(reductions, 1)
    const calendar = performance.now()
    await open('calendar')
    await page.locator('.ops-calendar ~ p.ops-card').waitFor()
    t.diagnostic('Calendar (ms) ' + Math.round(performance.now() - calendar))
    const dayRead = page.waitForResponse(res => res.url() === api + 'staff/calendar/?start_date=2026-12-30&end_date=2026-12-30&page=1')
    await page.locator('.ops-calendar input').fill('2026-12-30')
    await dayRead
    await fit()
    await open('quotes')
    await page.locator('.ops-choice').first().click()
    await page.fill('[name=customer]', '47')
    await page.fill('[name=start]', '2026-12-28')
    await page.fill('[name=end]', '2026-12-29')
    await fit()
    await page.locator('.ops-submit').click()
    assert.equal(issued, 0)
    await page.locator('.ops-submit').click()
    await page.locator('.ops-card[role=status]').waitFor()
    assert.equal(issued, 1)
    assert(!reads.some(path => path.includes('finance') || path.includes('topups')))
    grants = ['finance']
    reads.length = 0
    await page.goto(origin + '/staff/bookings/' + id)
    await page.locator('.staff-notice').waitFor()
    assert(!reads.some(path => path.startsWith('staff/bookings/')))
    assert.deepEqual(errors, [])
  })
}
