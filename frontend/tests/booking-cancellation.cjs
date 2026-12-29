// NODE_PATH=<directory containing playwright-core> node --test tests/booking-cancellation.cjs
const { test } = require('node:test')
const assert = require('node:assert/strict')
const { chromium } = require('playwright-core')

const origin = 'http://localhost:8042'
const id = '732dc528-18dc-407d-a326-8291dfa4975b'
const path = '/account/bookings/'+id
const unit = {currency: 'USD', currency_exponent: 2}
const item = {model: 'camera', names: {ar: 'كاميرا سينمائية', en: 'Cinema camera kit'}, quantity: 1, line_key: 'sample',
    rent_minor: '2400', deposit_minor: '4500'}
const agreement = {cancellation: {full_refund_before_hours: 24, later_fee: 'first_cancelled_saved_day_per_unit'}, start_date: '2026-12-27', end_date: '2026-12-28', days: 2,
    pickup_starts_at: '2026-12-27T09:00:00+02:00',
    pickup_ends_at: '2026-12-27T12:00:00+02:00',
    return_due_at: '2026-12-28T16:00:00+02:00', timezone: 'Asia/Gaza', items: [item],
    contact: {name: 'Test User', email: 'test@example.invalid', phone: '+15550000000'}, kind: 'personal', terms: null, policy_id: null, ...unit}
const booking = {booking_id: id, revision: 1, state: 'confirmed', available_actions: ['amend', 'cancel'], agreement, lines: [item], ...unit,
    rent_minor: '2400', deposit_minor: '4500'}
const difference = {...unit, agreement: {...agreement, items: [],
    rent_minor: '0', deposit_minor: '0'},
    base_revision: 1, fee_minor: '1200', rent_refund_minor: '1200', deposit_release_minor: '4500',
    new_rent_minor: '0', new_deposit_minor: '0', amount_due_minor: '0', wallet_credit_minor: '5700',
    cancelled_days: [{line_key: 'sample', slot: 1, start_date: agreement.start_date, end_date: agreement.end_date, daily_minor: '1200'}]}

for (const [lang, width] of [['ar', 1440], ['ar', 360], ['en', 320], ['en', 1280]]) {
  test(`Booking cancellation · ${lang} · ${width}px`, { timeout: 45000 }, async t => {
    const browser = await chromium.launch({ channel: 'chrome' })
    t.after(() => browser.close())
    const page = await browser.newPage({ viewport: { width, height: width < 400 ? 720 : 900 } })
    const errors = []
    page.on('pageerror', e => errors.push(e.stack?.slice(0, 330)))
    page.setDefaultTimeout(4300)
    await page.addInitScript(l => {localStorage.setItem('rentiva.browser-session', 'synthetic'); localStorage.setItem('rentiva.locale', l)}, lang)
    const open = page.locator('.booking-payment .booking-danger')
    let requested = 0, committed = 0, mode = 'ok', cancelled = false
    const requests = []
    let graceMinutes = 60
    let quoteTtl = 300000
    let confirmations = 0
    await page.route('**/*', async r => {
      const url = new URL(r.request().url())
      if (url.origin !== origin) return r.abort()
      if (!url.pathname.startsWith('/api/')) return r.continue()
      const u = url.pathname.slice('/api/v1/'.length)
      const reply = (json, status = 200) => r.fulfill({json, status})
      if (u === 'auth/jwt/refresh/') return reply({access: 'test'})
      if (u === 'auth/csrf/') return reply({csrfToken: 'test'})
      if (u === 'auth/users/me/') return reply({full_name: 'Preview User', id: 44, is_active: true, first_name: 'Demo', last_name: 'Customer'})
      if (u === 'profile/me/') return reply({preferred_language: lang, theme: 'light', phone: '+15550000000'})
      if (u === 'operating-status/') return reply({rentals_enabled: true})
      if (u === 'wallet/') return reply({ ...unit, available_minor: '500000', held_minor: '0' })
      if (u === 'bookings/' && r.request().method() === 'POST') {
        confirmations++
        assert.deepEqual(r.request().postDataJSON(), {quote_id: id, revision: 1})
        assert.ok(r.request().headers()['idempotency-key'])
        return reply(booking, 201)
      }
      if (u === 'quotes/' + id + '/') {
        const pickup = new Date(Date.now() + 22 * 3600000).toISOString()
        return reply({
          ...booking, quote_id: id, booking_id: null, channel: 'cart',
          expires_at: new Date(Date.now() + quoteTtl).toISOString(),
          agreement: { ...agreement, pickup_starts_at: pickup,
            cancellation: { ...agreement.cancellation, grace_minutes: graceMinutes }, items: [
            { ...item, daily_minor: '1200' },
            { ...item, line_key: 'extra', quantity: 2, daily_minor: '1500' },
          ] },
        })
      }
      if (u === 'bookings/'+id+'/' && ['grace', 'standard', 'long-standard', 'expired-grace'].includes(mode)) {
        const now = Date.now()
        const pickupHours = mode === 'long-standard' ? 31 * 24 : mode === 'standard' ? 28 : 22
        return reply({ ...booking, agreement: {
          ...agreement, pickup_starts_at: new Date(now + pickupHours * 3600000).toISOString(),
          cancellation: { ...agreement.cancellation, grace_minutes: 60,
            grace_ends_at: new Date(now + (mode === 'grace' ? 3599000 : -1000)).toISOString() },
        } })
      }
      if (u === 'bookings/'+id+'/') return reply(cancelled ? {...booking, state: 'cancelled', revision: 2, difference, available_actions: ['copy'], rent_minor: '0', deposit_minor: '0', agreement: difference.agreement} : booking)
      if (u.endsWith('/preview/')) {
        requested++
        if (mode === 'grace') {
          return reply({ preview_id: id, action: 'cancel', expires_at: new Date(Date.now() + 600000).toISOString(),
            difference: { ...difference, fee_minor: '0', rent_refund_minor: '2400', wallet_credit_minor: '6900' },
          })
        }
        assert.deepEqual(r.request().postDataJSON(), {action: 'cancel', revision: 1})
        if (mode === 'reject') return reply({code: 'booking_revision_conflict'}, 409)

        return reply({preview_id: '847e3f86-3007-4fea-9105-a842120fd0c2', action: 'cancel', expires_at: new Date(Date.now() + (mode === 'expired' ? -4000 : 300000)).toISOString(), difference})
      }
      if (u.endsWith('/changes/')) {
        committed++
        requests.push(r.request().headers()['idempotency-key'])
        assert.equal(r.request().postDataJSON().preview_id, '847e3f86-3007-4fea-9105-a842120fd0c2')
        if (mode === 'conflict') return reply({code: 'change_preview_changed'}, 409)
        cancelled = true
        if (mode === 'lost') return r.abort()
        return reply({...booking, state: 'cancelled', revision: 2}, 201)
      }
      if (u.startsWith('operations/')) return reply({...booking, state: 'cancelled', revision: 2, difference})
      return reply({grants: [], results: [], count: 0, merge_count: 0, lines: []})
    })

    const dialog = page.locator('dialog[open]'), red = dialog.locator('.confirmation-danger'), keep = dialog.locator('.button-secondary').last()
    const info = () => dialog.locator('.booking-amount-total').waitFor()

    if (width === 360) {
      await page.goto(origin + path + '/cancel')
      await info()
      await keep.click()
      await page.waitForURL(origin + path)
      assert.equal(committed, 0)
      requested = 0
    } else {
      await page.goto(origin + path)
    }
    await open.waitFor()
    assert.equal(requested, 0)
    await open.click()
    await info()
    assert.equal(page.url(), origin + path)
    assert.equal(requested, 1)
    assert.ok(await keep.evaluate(el => el === document.activeElement))
    const amount = await dialog.locator('.booking-amount-total').innerText()
    assert.ok(/57|٥٧/.test(amount), amount)
    assert.equal(await dialog.locator('.booking-amounts > div').count(), 5)
    await page.evaluate(() => document.fonts.ready)

    const dims = await dialog.evaluate(el => [el.scrollWidth-el.clientWidth, el.getBoundingClientRect().height-innerHeight])
    assert.ok(dims.every(d => d <= 1), JSON.stringify(dims))
    await page.keyboard.press('Escape')
    await dialog.waitFor({state: 'detached'})
    assert.ok(await open.evaluate(el => el === document.activeElement))
    assert.equal(committed, 0)
    await open.click()
    await info()
    await keep.click()
    assert.equal(committed, 0)
    mode = 'expired'
    await open.click()
    await dialog.locator('.status-message.feedback-error').waitFor()
    assert.equal(await red.count(), 0)
    mode = 'reject'
    await dialog.locator('.feedback-stack button').click()
    await dialog.locator('.feedback-stack button').waitFor()
    assert.equal(await red.count(), 0)
    mode = 'ok'
    await dialog.locator('.feedback-stack button').click()
    await info()
    await dialog.locator('summary').click()
    await dialog.locator('.booking-history li').waitFor()
    assert.equal(committed, 0)
    mode = 'conflict'
    await red.click()
    await dialog.locator('.feedback-stack button').waitFor()
    assert.equal(await red.count(), 0)
    mode = 'ok'
    await dialog.locator('.feedback-stack button').click()
    await info()
    if (width > 1000) mode = 'lost'
    await red.evaluate(button => {button.click(); button.click()})
    await dialog.waitFor({state: 'detached'})
    await page.locator('.booking-stack > .status-message.feedback-success').first().waitFor()
    assert.equal(committed, 2)
    assert.deepEqual(errors, [])
    assert.equal(new Set(requests).size, 2)
    assert.ok(requests.every(Boolean))
    assert.equal(await open.count(), 0)
    const receipt = page.locator('.booking-payment .booking-money-groups')
    await receipt.waitFor()
    assert.match(await receipt.innerText(), /57|٥٧/)
    assert.match(await receipt.innerText(), /12|١٢/)
    assert.match(await receipt.innerText(), /45|٤٥/)
    assert.match(await page.locator('.booking-stack > .status-message.feedback-success').first().innerText(), /57|٥٧/)
    if (width === 360) await page.clock.install()
    await page.goto(origin + '/checkout/' + id)
    const prompt = page.locator('#quote-payment button[aria-haspopup=dialog]')
    const acknowledge = dialog.getByRole('checkbox')
    const finalize = dialog.locator('.confirmation-dialog-actions .button-primary')
    const rule = dialog.locator('.booking-grace-rule')
    assert.equal(await page.locator('#quote-payment .booking-fee-note').count(), 0)
    await prompt.click()
    await rule.waitFor()
    assert.match(await rule.innerText(), /60|٦٠/)
    const cancellationTerms = dialog.locator('.booking-fee-note')
    const terms = await cancellationTerms.innerText()
    assert.match(terms, lang === 'ar' ? /أقل من (24|٢٤) ساعة/ : /less than 24 hours/)
    assert.match(terms, lang === 'ar' ? /من الأجرة المدفوعة/ : /from the rent you paid/)
    assert.match(terms, lang === 'ar' ? /الضمان كاملًا/ : /deposit is returned in full/)
    assert.match(terms, /42|٤٢/)
    assert.equal(await cancellationTerms.locator('time').count(), 0)
    assert.equal(await dialog.locator('.booking-fee-warning').count(), 0)
    assert.ok(await finalize.isDisabled())
    assert.ok(!(await acknowledge.isChecked()))
    assert.equal(confirmations, 0)
    await acknowledge.focus()
    await page.keyboard.press('Space')
    assert.ok(await finalize.isEnabled())
    await page.keyboard.press('Escape')
    await dialog.waitFor({state: 'detached'})
    assert.ok(await prompt.evaluate(button => document.activeElement === button))
    await prompt.click()
    assert.ok(!(await acknowledge.isChecked()))
    assert.ok(await finalize.isDisabled())
    assert.equal(confirmations, 0)
    await keep.click()
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    graceMinutes = 120
    await page.reload()
    await prompt.click()
    await rule.waitFor()
    assert.match(await rule.innerText(), /120|١٢٠/)
    graceMinutes = 0
    await page.reload()
    await prompt.click()
    const warning = dialog.locator('.booking-fee-warning')
    await warning.waitFor()
    assert.match(await warning.innerText(), /42|٤٢/)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    if (width === 360) {
      await acknowledge.check()
      await page.clock.fastForward(301000)
      await dialog.locator('.status-message.feedback-error').waitFor()
      assert.ok(await finalize.isDisabled())
      assert.equal(confirmations, 0)
      await keep.click()
      quoteTtl = 600000
      await page.reload()
      await prompt.click()
    }
    cancelled = false
    await acknowledge.check()
    await finalize.click()
    await page.waitForURL(origin + path)
    assert.equal(confirmations, 1)
    mode = 'grace'
    cancelled = false
    await page.goto(origin + path)
    await page.locator('.booking-payment .booking-fee-note time').waitFor()
    await open.click()
    await info()
    assert.match(await dialog.locator('.booking-amount-total').innerText(), /69|٦٩/)
    assert.ok(await dialog.locator('time').count() >= 2)
    await keep.click()
    assert.equal(committed, 2)

    const deadlineNotice = page.locator('.booking-refund-deadline')
    const graceEnded = new RegExp(lang === 'ar' ? 'انتهت مهلة الإلغاء المجاني' : 'The free cancellation period has ended')
    if (width === 360) {
      await page.clock.fastForward(3600000)
    } else {
      mode = 'expired-grace'
      await page.reload()
    }
    await deadlineNotice.getByText(graceEnded).waitFor()
    assert.equal(await deadlineNotice.locator('time').count(), 0)
    assert.equal(await page.locator('.booking-refund-deadline-active').count(), 0)
    assert.ok(await open.isEnabled())

    mode = 'standard'
    await page.reload()
    await page.locator('.booking-refund-deadline-active time').waitFor()
    assert.match(await deadlineNotice.innerText(),
      lang === 'ar' ? /الإلغاء المجاني متاح/ : /Free cancellation is available/)
    assert.ok(!(await deadlineNotice.getByText(graceEnded).count()))
    if (width === 360) {
      mode = 'long-standard'
      await page.reload()
      await page.locator('.booking-refund-deadline-active time').waitFor()
      // Each browser clock jump must fit a signed 32-bit millisecond interval.
      await page.clock.fastForward(13 * 86400000)
      await page.clock.fastForward(13 * 86400000)
      assert.equal(await page.locator('.booking-refund-deadline-active time').count(), 1)
      await page.clock.fastForward(5 * 86400000)
      await deadlineNotice.getByText(graceEnded).waitFor()
    }
    assert.deepEqual(errors, [])
  })
}
