import { useRef, useState } from 'react'
import type { ReactNode, Ref } from 'react'
import { ArrowRight, CheckCircle2, ShoppingCart } from 'lucide-react'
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

export function CartEditMessage({ error, packageChanged, lineErrorId }: {
  error: Error; packageChanged?: boolean; lineErrorId?: string
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const status = error instanceof RentalError ? error.status : 0
  if (error instanceof RentalError && error.code === 'cart_quantity_unavailable') {
    const body = error.body as { models?: string[] }
    return <p id={lineErrorId} className="field-error" role="alert">{lineErrorId ? t.stockLineRejected : t.stockRejected}
      {!lineErrorId && Array.isArray(body.models) && <> · <bdi>{body.models.join(', ')}</bdi></>}
    </p>
  }
  if (error instanceof RentalError && error.code === 'cart_verification_unavailable') {
    return <p id={lineErrorId} className="field-error" role="alert">{t.availabilityUnknown}</p>
  }
  return <p id={lineErrorId} className="field-error" role="alert">{status === 409 ? t.cartChanged
    : status === 400 ? packageChanged ? t.packageChanged : t.cartRejected
      : t.saveUnknown}</p>
}

export function CartSelectionNotice({ message, linkRef }: { message: string; linkRef?: Ref<HTMLAnchorElement> }) {
  const t = rentalCopy[usePreferences().locale]
  return <div className="cart-add-confirmation feedback-success">
    <p role="status"><CheckCircle2 size={17} aria-hidden="true" />{message}</p>
    <Link className="cart-add-view" to="/cart" ref={linkRef}>
      {t.viewCart}<ArrowRight size={17} className="cart-add-arrow" aria-hidden="true" />
    </Link>
  </div>
}

function cartEditRejected(error: Error) {
  return error instanceof RentalError && [400, 409].includes(error.status)
}

export function AddToCart({ lines, dates, label, quantityControl, savedQuantity, canAdd = true }: {
  lines: NewLine[]; dates?: DateRange; label: string; quantityControl: ReactNode; savedQuantity?: number; canAdd?: boolean
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const cart = useCart()
  const edit = useCartEdit()
  const sent = useRef(false)
  const selectionKey = JSON.stringify([lines, dates])
  const [submittedKey, setSubmittedKey] = useState<string>()
  const [reviewedConflict, setReviewedConflict] = useState<number>()
  const keyboardTrigger = useRef<HTMLButtonElement | null>(null)
  const current = cart.data
  const saved = Boolean(savedQuantity)
  const added = edit.isSuccess && submittedKey === selectionKey
  const unconfirmed = edit.error !== null && !cartEditRejected(edit.error)
  const conflict = Boolean(dates && current?.lines.length && current.start_date && current.end_date
    && (dates.start_date !== current.start_date || dates.end_date !== current.end_date))

  function add(trigger: HTMLButtonElement, acknowledgeDifferentDates = false) {
    if (!canAdd || !current || cart.busy || cart.isError || unconfirmed) return
    if (conflict && (!acknowledgeDifferentDates || reviewedConflict !== current.revision)) {
      setReviewedConflict(current.revision)
      return
    }
    if (sent.current) return
    sent.current = true
    setSubmittedKey(selectionKey)
    keyboardTrigger.current = trigger.matches(':focus-visible') ? trigger : null
    const next = { ...cartRevision(current), lines: [...retainedLines(current.lines), ...lines] }
    edit.mutate(dates ? { ...next, ...dates } : next, {
      onSuccess() { sent.current = false },
      onError(error) {
        if (cartEditRejected(error)) sent.current = false
      },
    })
  }

  return <div className="cart-add">
    <div className="rental-purchase-row">
      {quantityControl}
      <button className="button button-primary" type="button" onClick={(event) => add(event.currentTarget)}
        disabled={!canAdd || !current || cart.isError || cart.busy || unconfirmed}>
        <ShoppingCart size={18} aria-hidden="true" />{edit.isPending ? g.loading : saved || added ? t.addMore : label}
      </button>
    </div>
    {added ? <CartSelectionNotice message={t.added} linkRef={(link) => {
      if (!link || !keyboardTrigger.current) return
      if (document.activeElement === document.body) link.focus()
      keyboardTrigger.current = null
    }} /> : saved && <CartSelectionNotice message={t.equipmentInCart(new Intl.NumberFormat(locale).format(savedQuantity ?? 0))} />}
    {!cart.online && <p className="field-error" role="status">{g.loadError}</p>}
    {cart.online && cart.isPending && <p className="muted" role="status">{g.loading}</p>}
    {cart.online && cart.isError && <div role="alert"><p>{g.loadError}</p>
      <button type="button" className="button button-secondary" onClick={() => { void cart.refetch() }}>{g.retry}</button></div>}
    {conflict && current?.start_date && current.end_date && dates && reviewedConflict === current.revision && (
      <div className="rental-notice">
        <p role="status">{t.dateConflict}</p>
        <dl className="rental-totals">
          <div><dt>{t.currentDates}</dt><dd><DateSpan start={current.start_date} end={current.end_date} /></dd></div>
          <div><dt>{t.selectedDates}</dt><dd><DateSpan start={dates.start_date} end={dates.end_date} /></dd></div>
        </dl>
        <button type="button" className="button button-secondary" onClick={(event) => add(event.currentTarget, true)}
          disabled={!canAdd || cart.busy || unconfirmed}>{t.useDates}</button>
        {!saved && <Link className="text-link" to="/cart">{t.viewCart}</Link>}
      </div>
    )}
    {edit.error && (unconfirmed || submittedKey === selectionKey) && <>
      <CartEditMessage error={edit.error} packageChanged={lines.some((line) => 'package' in line)} />
      {unconfirmed && <Link className="text-link" to="/cart">{t.viewCart}</Link>}
    </>}
  </div>
}
