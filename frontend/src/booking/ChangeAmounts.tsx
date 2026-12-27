import { Clock3 } from 'lucide-react'
import { DateSpan } from '../catalog/ui'
import { usePreferences } from '../preferences'
import type { Agreement, Booking, Difference } from './api'
import { BookingAmount, BookingTime, itemName, useBookingCopy, useExpired } from './ui'

export function standardRefundDeadline(agreement: Agreement) {
  const boundary = Date.parse(agreement.pickup_starts_at) - agreement.cancellation?.full_refund_before_hours * 3600000
  return Number.isFinite(boundary) ? new Date(boundary).toISOString() : undefined
}

export function effectiveGrace(agreement: Agreement) {
  const rules = agreement.cancellation
  if (!rules?.grace_ends_at) return undefined
  const standard = standardRefundDeadline(agreement)
  return standard && Date.parse(rules.grace_ends_at) > Date.parse(standard) ? rules.grace_ends_at : undefined
}

export function RefundDeadline({ agreement }: { agreement: Agreement }) {
  const t = useBookingCopy()
  const deadline = standardRefundDeadline(agreement)
  const graceEnd = effectiveGrace(agreement)
  const graceExpired = useExpired(graceEnd)
  const standardExpired = useExpired(deadline)
  if (!deadline || !agreement.items.length) return null

  const activeGrace = !graceExpired ? graceEnd : undefined
  const freeUntil = activeGrace ?? (standardExpired ? undefined : deadline)
  return <div aria-live="polite"
    className={`booking-fee-note booking-refund-deadline${freeUntil ? ' booking-refund-deadline-active' : ''}`}>
    <Clock3 size={18} aria-hidden="true" />
    <div>
      {freeUntil ? <>
        <span>{activeGrace ? t.graceActive : t.refundUntil}</span>
        <strong><BookingTime seconds={Boolean(activeGrace)} value={freeUntil} zone={agreement.timezone} /></strong>
      </> : <>
        <strong>{t.freeCancellationEnded}</strong>
        <span>{t.reviewCancellationRefund}</span>
      </>}
    </div>
  </div>
}

export function QuoteCancellationTerms({ agreement }: { agreement: Agreement }) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const rules = agreement.cancellation
  const late = useExpired(standardRefundDeadline(agreement))
  const pickupStarted = useExpired(agreement.pickup_starts_at)
  if (!rules || !agreement.items.length) return null

  const number = new Intl.NumberFormat(locale)
  const minutes = rules.grace_minutes ?? 0
  const hours = number.format(rules.full_refund_before_hours)
  const graceOffered = minutes > 0 && !pickupStarted
  const fee = agreement.items.reduce<bigint | null>((sum, item) => {
    if (sum === null || item.daily_minor == null) return null
    return sum + BigInt(item.daily_minor) * BigInt(item.quantity)
  }, 0n)
  const immediateFee = late && !graceOffered && fee !== 0n

  return <div className={immediateFee ? 'booking-fee-note booking-fee-warning' : 'booking-fee-note'}>
    {fee === 0n ? <strong>{t.fullyReturned}</strong> : <>
      {graceOffered
        ? <strong className="booking-grace-rule">{t.quoteFreeGrace(number.format(minutes))}</strong>
        : !late && <strong>{t.quoteFreeBeforePickup(hours)}</strong>}
      <span>
        {graceOffered ? t.quoteFeeAfterGrace(hours) : late ? t.quoteFeeNow : t.quoteFeeBeforePickup(hours)}{' '}
        {fee === null ? t.quoteFirstDayRent : <strong><BookingAmount unit={agreement} value={fee.toString()} /></strong>}{' '}
        {t.quoteFeeFromRent}
      </span>
      <span>{t.quoteDepositBack}</span>
    </>}
  </div>
}

export function DifferenceAmounts({ difference, amend }: { difference: Difference; amend: boolean }) {
  const t = useBookingCopy()
  const totals = [
    { label: t.newRent, value: difference.agreement.rent_minor },
    { label: t.newDeposit, value: difference.agreement.deposit_minor },
  ]
  const originalRent = BigInt(difference.fee_minor) + BigInt(difference.rent_refund_minor)
  const movements = [
    ...(!amend ? [{ label: t.rentBeforeCancel, value: originalRent.toString() }] : []),
    ...(amend ? [
      { label: t.rentCharged, value: difference.new_rent_minor },
      { label: t.depositAdded, value: difference.new_deposit_minor },
    ] : []),
    { label: t.retainedFee, value: difference.fee_minor },
    { label: t.rentRefund, value: difference.rent_refund_minor },
    { label: t.released, value: difference.deposit_release_minor },
    { label: t.due, value: difference.amount_due_minor, total: true },
    { label: t.credit, value: difference.wallet_credit_minor, total: true },
  ].filter(({ value, label }) => value !== '0' || (!amend && (label === t.retainedFee || label === t.credit)))
  return <div className="booking-money-groups">
    {amend && <section><h3>{t.updatedAgreement}</h3><AmountRows unit={difference} amounts={totals} /></section>}
    <section>
      {amend && <h3>{t.walletMovement}</h3>}
      {movements.length ? <AmountRows unit={difference} amounts={movements} /> : <p className="muted">{t.noWalletMovement}</p>}
    </section>
  </div>
}

function AmountRows({ amounts, unit }: {
  amounts: { label: string; value: string; total?: boolean }[]; unit: Difference
}) {
  return <dl className="booking-amounts">
    {amounts.map(({ label, value, total }) => <div key={label} className={total ? 'booking-amount-total' : undefined}>
      <dt>{label}</dt><dd><BookingAmount unit={unit} value={value} /></dd>
    </div>)}
  </dl>
}

export function RemovedDays({ difference, booking }: { difference: Difference; booking: Booking }) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  return <details className="booking-card booking-terms">
    <summary>{t.removed}</summary>
    <ul className="booking-history">{difference.cancelled_days.map((row) => {
      const index = booking.lines.findIndex((line) => line.line_key === row.line_key)
      const item = booking.agreement.items.find((entry) => entry.line_key === row.line_key) ?? booking.agreement.items[index]
      return <li key={`${row.line_key}:${row.slot}:${row.start_date}:${row.end_date}`}>
        <div>{item && <strong><bdi>{itemName(item, locale)}</bdi></strong>}<small><DateSpan start={row.start_date} end={row.end_date} /></small></div>
        <BookingAmount unit={difference} value={row.daily_minor} />
      </li>
    })}</ul>
  </details>
}
