// Browser regression against the local Vite preview. All API responses stay in this context.
// NODE_PATH=<directory containing playwright-core> node --test tests/staff-entry.cjs
const { test } = require('node:test')
const assert = require('node:assert/strict')
const { chromium } = require('playwright-core')

const origin = 'http://localhost:8042'
const api = origin + '/api/v1/'

for (const mobile of [false, true]) {
  test(mobile ? 'English, dark, reduced motion, settings' : 'Arabic, light, full motion, finance', { timeout: 45000 }, async t => {
    const browser = await chromium.launch({ channel: 'chrome' })
    t.after(() => browser.close())
    const page = await browser.newPage({
      viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 800 },
      reducedMotion: mobile ? 'reduce' : 'no-preference',
    })
    page.setDefaultTimeout(10000)
    const errors = []
    page.on('pageerror', error => errors.push(error.name))
    const language = mobile ? 'en' : 'ar'
    await page.addInitScript(locale => {
      localStorage.setItem('rentiva.browser-session', 'synthetic')
      localStorage.setItem('rentiva.locale', locale)
    }, language)
    let mode = 'success'
    let reads = 0
    let credential
    let verified = false
    const gate = Promise.withResolvers()
    const pending = Promise.withResolvers()
    await page.route('**/*', async route => {
      const url = route.request().url()
      if (!url.startsWith(origin + '/')) return route.abort()
      if (!url.startsWith(api)) return route.continue()
      const path = url.slice(api.length)
      const reply = (json, status = 200) => route.fulfill({ json, status })
      const expires_at = new Date(Date.now() + 600_000).toISOString()
      switch (path) {
        case 'auth/csrf/': return reply({ csrfToken: 'test' })
        case 'auth/jwt/refresh/': return reply({ access: 'test' })
        case 'profile/me/': return reply({ preferred_language: language, theme: mobile ? 'dark' : 'light' })
        case 'staff/me/': return reply({ grants: mode === 'denied' ? [] : [mobile ? 'settings.manage' : 'finance'] })
        case 'staff/verification/':
          return reply({ state: verified && mode !== 'expired' ? 'ready' : 'locked', expires_at, origin })
        case 'staff/verification/options/':
          if (mode === 'offline') return route.abort()
          return reply({ challenge_id: crypto.randomUUID(), public_key: {
            challenge: Buffer.from(crypto.randomUUID()).toString('base64url'),
            rpId: 'localhost', allowCredentials: [{ type: 'public-key', id: credential }], userVerification: 'required',
          } })
        case 'staff/verification/verify/':
          if (mode === 'rejected') return reply({ code: 'staff_verification_failed' }, 403)
          verified = true
          return reply({ state: 'ready', expires_at, proof: null })
        case 'staff/topups/?page=1':
        case 'staff/topup-channel/':
          if (mode === 'error') return reply({}, 503)
          reads++
          pending.resolve()
          await gate.promise
          return reply(mobile ? { channel: null } : { count: 0, next: null, previous: null, results: [] })
        default: return reply({}, 404)
      }
    })
    const cdp = await page.context().newCDPSession(page)
    await cdp.send('WebAuthn.enable')
    await cdp.send('WebAuthn.addVirtualAuthenticator', { options: {
      protocol: 'ctap2', transport: 'internal', hasResidentKey: true,
      hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true,
    } })
    await page.goto(origin + '/account')
    credential = await page.evaluate(async () => {
      const bytes = () => crypto.getRandomValues(new Uint8Array(32))
      return (await navigator.credentials.create({ publicKey: {
        challenge: bytes(), rp: { name: 'Local test', id: 'localhost' },
        user: { id: bytes(), name: 'test', displayName: 'test' },
        pubKeyCredParams: [{ alg: -7, type: 'public-key' }],
      } })).id
    })
    const trigger = page.locator('.header-staff-link')
    const dialog = page.locator('.staff-verify-dialog')
    const submit = dialog.locator('button[type=submit]')
    const cancel = dialog.locator('.staff-verify-cancel')
    await trigger.click()
    await submit.waitFor()
    assert(await submit.evaluate(node => node === document.activeElement))
    const bounds = await submit.boundingBox()
    assert(bounds.width < (await dialog.boundingBox()).width * .85)
    assert(bounds.height >= (mobile ? 44 : 40))
    await page.keyboard.press('Shift+Tab')
    await page.keyboard.press('Shift+Tab')
    assert(await cancel.evaluate(node => node === document.activeElement))
    await page.keyboard.press('Escape')
    await page.waitForFunction(() => document.activeElement.matches('.header-staff-link'))
    await trigger.click()
    await submit.waitFor()
    const measurements = () => page.evaluate(() => window.entryResult)
    await page.evaluate(() => {
      const result = window.entryResult = { started: 0, duration: 0, loading: false }
      new MutationObserver(() => {
        const moving = document.querySelector('.staff-transition')
        if (moving && !result.started) result.started = performance.now()
        if (!moving && result.started && !result.duration) result.duration = performance.now() - result.started
        if (location.pathname.startsWith('/staff') && document.querySelector('.loading-state')) result.loading = true
      }).observe(document.body, { subtree: true, childList: true })
    })
    for (mode of ['offline', 'rejected', 'denied', 'expired', 'error']) {
      await submit.click()
      await dialog.locator('[role=alert]').waitFor()
      assert.equal((await measurements()).started, 0)
      assert.equal(page.url(), origin + '/account')
    }
    mode = 'success'
    await submit.click()
    await pending.promise
    assert(await dialog.locator('.staff-verify-wait').isVisible())
    assert.equal((await measurements()).started, 0)
    gate.resolve()
    await page.waitForURL(origin + (mobile ? '/staff/topup-channel' : '/staff/finance'))
    await page.locator(mobile ? '.money-form-card' : '.rv-sheet').waitFor()
    await page.waitForFunction(() => document.activeElement.id === 'staff-main')
    const { duration, loading } = await measurements()
    assert(mobile ? duration > 0 && duration < 1000 : duration >= 2000 && duration < 3100)
    assert.equal(loading, false)
    assert.equal(reads, 1)
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    await page.locator('.rv-store-return').click()
    await page.waitForURL(origin + '/')
    assert.deepEqual(errors, [])
  })
}
