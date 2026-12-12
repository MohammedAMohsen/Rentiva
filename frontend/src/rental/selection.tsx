import { useState } from 'react'
import { ShoppingCart } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { DateRange } from '../catalog/api'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { cartRevision, RentalError, retainedLines, useCart, useCartEdit } from './api'
import type { NewLine } from './api'
import { rentalCopy } from './copy'

export function UnitAmount({ amount }: { amount: string | null }) {
  const { locale } = usePreferences()
  return amount ? <bdi className="amount" dir="ltr">{amount}</bdi> : <span>{rentalCopy[locale].priceMissing}</span>
}

export function DateSpan({ start, end }: { start: string; end: string }) {
  const { locale } = usePreferences()
  const display = new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeZone: 'UTC' })
  return <bdi>{display.formatRange(new Date(start), new Date(end))}</bdi>
}

export function CartEditMessage({ error, packageChanged }: { error: Error; packageChanged?: boolean }) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const status = error instanceof RentalError ? error.status : 0
  return <p className="field-error" role="alert">{status === 409 ? t.cartChanged
    : status === 400 ? packageChanged ? t.packageChanged : t.cartRejected
      : t.saveUnknown}</p>
}

export function AddToCart({ lines, dates, label }: { lines: NewLine[]; dates?: DateRange; label: string }) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const cart = useCart()
  const edit = useCartEdit()
  const [reviewedConflict, setReviewedConflict] = useState<number>()
  const current = cart.data
  const conflict = Boolean(dates && current?.lines.length && current.start_date && current.end_date
    && (dates.start_date !== current.start_date || dates.end_date !== current.end_date))

  function add(acknowledgeDifferentDates = false) {
    if (!current || cart.busy || cart.isError) return
    if (conflict && (!acknowledgeDifferentDates || reviewedConflict !== current.revision)) {
      setReviewedConflict(current.revision)
      return
    }
    const next = { ...cartRevision(current), lines: [...retainedLines(current.lines), ...lines] }
    edit.mutate(dates ? { ...next, ...dates } : next)
  }

  return <div className="cart-add">
    <button className="button button-primary" type="button" onClick={() => add()}
      disabled={!current || cart.isError || cart.busy || edit.isSuccess}>
      <ShoppingCart size={18} aria-hidden="true" />{edit.isPending ? g.loading : label}
    </button>
    {cart.isPending && <p className="muted" role="status">{g.loading}</p>}
    {cart.isError && <div role="alert"><p>{g.loadError}</p>
      <button type="button" className="button button-secondary" onClick={() => { void cart.refetch() }}>{g.retry}</button></div>}
    {conflict && current?.start_date && current.end_date && dates && reviewedConflict === current.revision && !edit.isSuccess && (
      <div className="rental-notice">
        <p role="status">{t.dateConflict}</p>
        <dl className="rental-totals">
          <div><dt>{t.currentDates}</dt><dd><DateSpan start={current.start_date} end={current.end_date} /></dd></div>
          <div><dt>{t.selectedDates}</dt><dd><DateSpan start={dates.start_date} end={dates.end_date} /></dd></div>
        </dl>
        <button type="button" className="button button-secondary" onClick={() => add(true)} disabled={cart.busy}>{t.useDates}</button>
        <Link className="text-link" to="/cart">{t.viewCart}</Link>
      </div>
    )}
    {edit.error && <CartEditMessage error={edit.error} packageChanged={lines.some((line) => 'package' in line)} />}
    {edit.isSuccess && <div><p role="status">{t.added}</p><Link className="text-link" to="/cart">{t.viewCart}</Link></div>}
  </div>
}
