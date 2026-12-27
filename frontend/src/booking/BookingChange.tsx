import { useCallback, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { CalendarDays, Wallet } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AccountField } from '../account/forms'
import { assertSessionVersion, useSession } from '../account/session'
import { localText, queryString, useOperatingStatus, useRead } from '../catalog/api'
import type { Equipment, Page } from '../catalog/api'
import { FetchState } from '../catalog/ui'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import { RequestError } from '../requests'
import { moneyPost } from '../wallet/api'
import type { Balance } from '../wallet/api'
import { problemAmount, useBookingRead, useBookingRefresh } from './api'
import type { Booking, ChangePreview, ChangeRequest } from './api'
import { DifferenceAmounts, RemovedDays } from './ChangeAmounts'
import {
  AgreementTerms, BookingAmount, BookingFetch, BookingFrame, BookingItemPhoto, BookingItems, BookingPagination, BookingPeriod, BookingTime, Recovery, bookingError,
  itemName, useBookingAttempt, useBookingCopy, useExpired,
} from './ui'

function bookingPath(id: string) {
  return `/account/bookings/${encodeURIComponent(id)}`
}

export default function BookingChange() {
  const params = useParams()
  const id = params.id?.toLowerCase() ?? ''
  const t = useBookingCopy()
  return <BookingFrame title={t.amend} intro={t.amendIntro}
    icon={CalendarDays} back={{ to: bookingPath(id), label: t.bookingDetails }}>
    <ChangeFlow key={id} id={id} />
  </BookingFrame>
}

function ChangeFlow({ id }: { id: string }) {
  const t = useBookingCopy()
  const navigate = useNavigate()
  const read = useBookingRead<Booking>(`bookings/${encodeURIComponent(id)}/`)
  const operating = useOperatingStatus()
  const operation = useBookingAttempt(`change.${id}`, (booking) =>
    navigate(bookingPath(id), { replace: true, state: { bookingResult: booking.state === 'cancelled' ? 'cancel' : 'amend' } }))
  const recovery = <section className="booking-card"><Recovery operation={operation} /></section>
  if (operation.attempt && (read.isError || !read.data || !read.data.available_actions.includes('amend'))) return recovery
  if (read.isError || !read.data) return <BookingFetch read={read} />
  if (!read.data.available_actions.includes('amend')) return <StatusMessage tone="error">{t.conflict}</StatusMessage>
  if (operation.attempt && !operating.data?.rentals_enabled) return recovery
  if (operating.isError || !operating.data) return <BookingFetch read={operating} />
  if (!operating.data.rentals_enabled) return <StatusMessage tone="error">{t.closed}</StatusMessage>
  return <ChangeEditor key={read.data.revision} booking={read.data} operation={operation} />
}

type AddedEquipment = { item: Equipment; quantity: number }

type AvailabilityIssue = {
  model: string; requested_quantity: number; verified_quantity: number | null; status: string
}

function ChangeError({ error, booking, added }: { error: unknown; booking: Booking; added: AddedEquipment[] }) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const body = error instanceof RequestError ? error.body : null
  const details = body && typeof body === 'object' && 'availability_issues' in body ? body.availability_issues : null
  const issues = Array.isArray(details) ? details.filter((row): row is AvailabilityIssue =>
    row && typeof row.model === 'string' && Number.isInteger(row.requested_quantity)
    && (row.verified_quantity === null || Number.isInteger(row.verified_quantity))) : []
  if (!issues.length) return <StatusMessage tone="error">{bookingError(error, t)}</StatusMessage>

  const names = new Map(booking.agreement.items.map(item => [item.model, itemName(item, locale)]))
  for (const { item } of added) names.set(item.slug, localText(item.names, locale))
  const number = new Intl.NumberFormat(locale)
  return <StatusMessage tone="error">
    <strong>{t.shortages}</strong>
    <span className="booking-shortages">
      {issues.map(({ model, requested_quantity, verified_quantity, status }) =>
        <span key={model}>
          <strong><bdi>{names.get(model) || model}</bdi></strong>
          <span>{t.requestedCount} {number.format(requested_quantity)} · {status === 'verification_unavailable'
            ? t.unverified : verified_quantity === null ? t.unavailable : `${t.verifiedCount} ${number.format(verified_quantity)}`}</span>
        </span>)}
    </span>
  </StatusMessage>
}

function ChangeEditor({ booking, operation }: {
  booking: Booking; operation: ReturnType<typeof useBookingAttempt>
}) {
  const { locale } = usePreferences()
  const t = useBookingCopy()
  const { version } = useSession()
  const refresh = useBookingRefresh()
  const [preview, setPreview] = useState<ChangePreview>()
  const [pending, setPending] = useState(false)
  const inFlight = useRef(false)
  const [error, setError] = useState<unknown>()
  const [added, setAdded] = useState<AddedEquipment[]>([])
  const { agreement } = booking
  const [start, setStart] = useState(agreement.start_date)
  const [end, setEnd] = useState(agreement.end_date)
  const [quantities, setQuantities] = useState<Record<string, string>>({})
  const altered = start !== agreement.start_date || end !== agreement.end_date || added.length > 0
    || booking.lines.some((line) => quantities[line.line_key] !== undefined && Number(quantities[line.line_key]) !== line.quantity)

  function updateAdded(items: AddedEquipment[]) {
    setError(undefined)
    setAdded(items)
  }

  async function getPreview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (inFlight.current || !altered) return
    const values: ChangeRequest = {
      action: 'amend', revision: booking.revision,
      quantities: booking.lines.flatMap((line) => {
        const quantity = Number(quantities[line.line_key] ?? line.quantity)
        return quantity === line.quantity ? [] : [{ line_key: line.line_key, quantity }]
      }),
      additions: added.map(({ item, quantity }) => ({ model: item.slug, quantity })),
    }
    if (start !== agreement.start_date) values.start_date = start
    if (end !== agreement.end_date || values.start_date) values.end_date = end
    inFlight.current = true
    setPending(true)
    setError(undefined)
    operation.reset()
    try {
      assertSessionVersion(version)
      const data = await moneyPost<ChangePreview>(`bookings/${booking.booking_id}/preview/`, locale, values)
      assertSessionVersion(version)
      setPreview(data)
    } catch (failure) {
      setError(failure)
      if (failure instanceof RequestError && failure.status === 409) refresh()
    } finally {
      inFlight.current = false
      setPending(false)
    }
  }

  if (operation.attempt) return <section className="booking-card"><Recovery operation={operation} /></section>

  return <>
    <div hidden={Boolean(preview)}>
      <div className="booking-layout">
        <form className="booking-card account-form booking-form" onSubmit={(event) => void getPreview(event)}>
          <fieldset className="booking-form-fields" disabled={pending || !!preview}>
            <legend>{t.editPeriod}</legend>
            <div className="account-fields-pair">
              <AccountField type="date" label={t.pickup} name="start_date" required value={start}
                onChange={(event) => { setError(undefined); setStart(event.target.value) }} />
              <AccountField type="date" label={t.return} name="end_date" required value={end} min={start}
                onChange={(event) => { setError(undefined); setEnd(event.target.value) }} />
            </div>
            <h2>{t.retained}</h2><p className="muted">{t.quantityHint}</p>
            <ul className="booking-amend-items">
              {booking.lines.map((line, index) => {
                const item = agreement.items.find((entry) => entry.line_key === line.line_key) ?? agreement.items[index]
                const name = item ? itemName(item, locale) : String(line.model_id)
                return <li key={line.line_key}>
                  <div className="booking-amend-equipment"><BookingItemPhoto photo={item?.card_image} /><div><strong><bdi>{name}</bdi></strong>
                    {item?.package && <small><bdi>{item.package_labels ? localText(item.package_labels, locale) : item.package}</bdi></small>}
                  </div></div>
                  <label><span className="sr-only">{t.quantity} {name}</span>
                    <input type="number" className="booking-quantity-input" required min={0} max={2147483647} step={1}
                      value={quantities[line.line_key] ?? line.quantity}
                      onChange={(event) => { setError(undefined); setQuantities({ ...quantities, [line.line_key]: event.target.value }) }} /></label>
                </li>
              })}
              {added.map(({ item, quantity }) => {
                const name = localText(item.names, locale)
                return <li key={item.slug}>
                  <div className="booking-amend-equipment"><BookingItemPhoto photo={item.card_image} /><strong><bdi>{name}</bdi></strong></div>
                  <label><span className="sr-only">{t.quantity} {name}</span><input type="number" className="booking-quantity-input" required min={1}
                    max={2147483647} step={1} value={quantity || ''} onChange={(event) => updateAdded(added.map((entry) =>
                      entry.item.slug === item.slug ? { ...entry, quantity: Number(event.target.value) } : entry))} /></label>
                  <button type="button" className="button button-secondary" onClick={() => updateAdded(added.filter((entry) => entry.item.slug !== item.slug))}>
                    {t.remove}<span className="sr-only"> {name}</span>
                  </button>
                </li>
              })}
            </ul>
            <AddEquipment selection={added} add={(item) => updateAdded([...added, { item, quantity: 1 }])} />
          </fieldset>
          <p className="booking-payment-effect">{t.baseUnchanged}</p>
          {Boolean(error || operation.error) && <ChangeError error={error ?? operation.error} booking={booking} added={added} />}
          <div className="booking-form-actions">
            <button type="submit" className="button button-primary" disabled={pending || !!preview || !altered}>
              {pending ? t.working : t.reviewChange}
            </button>
            <Link className="button button-secondary" to={bookingPath(booking.booking_id)}>{t.keep}</Link>
          </div>
        </form>
        <BookingPeriod period={agreement} title={t.currentPeriod} />
      </div>
    </div>
    {preview && <ChangeReview added={added} preview={preview} booking={booking} operation={operation}
      onEdit={() => { setError(operation.error); setPreview(undefined); operation.reset() }} />}
  </>
}

function AddEquipment({ selection, add }: { selection: AddedEquipment[]; add: (item: Equipment) => void }) {
  const { locale } = usePreferences()
  const t = useBookingCopy()
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const read = useRead<Page<Equipment>>(`catalog/${queryString({ q: query, page: String(page) })}`, Boolean(query))
  function search() {
    setPage(1)
    setQuery(draft.trim())
  }
  return <details className="booking-equipment-search">
    <summary>{t.newEquipment}</summary>
    <div className="booking-form-actions">
      <AccountField type="search" label={t.findEquipment} maxLength={120} value={draft}
        onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => {
          if (event.key === 'Enter') { event.preventDefault(); search() }
        }} />
      <button type="button" className="button button-secondary" onClick={search} disabled={!draft.trim()}>{t.search}</button>
    </div>
    {query && (read.isError || !read.data ? <BookingFetch read={read} /> : <>
      {read.data.results.length ? <ul className="booking-amend-items">
        {read.data.results.map((item) => <li key={item.slug}>
          <div className="booking-amend-equipment"><BookingItemPhoto photo={item.card_image} />
            <div><strong><bdi>{localText(item.names, locale)}</bdi></strong><small><bdi>{item.sku}</bdi></small></div></div>
          <button type="button" className="button button-secondary" disabled={selection.some((entry) => entry.item.slug === item.slug)}
            onClick={() => add(item)}>{t.add}<span className="sr-only"> {localText(item.names, locale)}</span></button>
        </li>)}
      </ul> : <p role="status">{t.noEquipment}</p>}
      <BookingPagination page={page} next={read.data.next} previous={read.data.previous} onPage={setPage} />
    </>)}
  </details>
}

function ChangeReview({ preview, booking, added, onEdit, operation }: {
  added: AddedEquipment[]
  preview: ChangePreview; booking: Booking; onEdit: () => void
  operation: ReturnType<typeof useBookingAttempt>
}) {
  const t = useBookingCopy()
  const expired = useExpired(preview.expires_at)
  const wallet = useBookingRead<Balance>('wallet/')
  const operating = useOperatingStatus()
  const { difference } = preview
  const amountDue = BigInt(difference.amount_due_minor)
  const focusReview = useCallback((node: HTMLHeadingElement | null) => { node?.focus() }, [])
  const available = wallet.data && (wallet.data.currency === difference.currency || !wallet.data.currency)
    ? BigInt(wallet.data.available_minor) : null
  const shortfall = available === null ? problemAmount(operation.error) : available < amountDue
    ? (amountDue - available).toString() : null
  const stale = operation.error instanceof RequestError && operation.error.status === 409
    && operation.error.code !== 'insufficient_funds'
  const disabled = expired || stale || Boolean(shortfall) || !operation.ready
    || (amountDue > 0n && (wallet.isError || available === null))

  function confirmChange() {
    if (disabled || operation.pending) return
    void operation.run({ key: crypto.randomUUID(), action: 'booking_change',
      booking_id: booking.booking_id, preview_id: preview.preview_id }, false)
  }

  return <div className="booking-layout">
    <div className="booking-stack">
      <BookingPeriod period={difference.agreement} title={t.selectedPeriod} />
      <BookingItems agreement={difference.agreement} title={t.equipment} />
      <AgreementTerms agreement={difference.agreement} />
      {difference.cancelled_days.length > 0 && <RemovedDays difference={difference} booking={booking} />}
    </div>
    <aside className="booking-card booking-payment">
      <div className="booking-card-heading"><h2 tabIndex={-1} ref={focusReview}><Wallet size={20} aria-hidden="true" />{t.financialChange}</h2></div>
      <DifferenceAmounts difference={difference} amend />
      <p className="muted">{t.expires} <BookingTime value={preview.expires_at} zone={booking.agreement.timezone} /></p>
      <p className="booking-payment-effect">{t.baseUnchanged}</p>
      {expired && <StatusMessage tone="error">{t.expiredChange}</StatusMessage>}
      {!!operation.error && <ChangeError error={operation.error} booking={booking} added={added} />}
      {amountDue > 0n && (wallet.isError || !wallet.data) && <FetchState error={wallet.isError ? new Error(t.loadFailed) : null} retry={() => void wallet.refetch()} />}
      {shortfall && <>
        <p className="booking-shortfall">{t.shortfall} <BookingAmount unit={difference} value={shortfall} /></p>
        <Link className="button button-secondary" to={operating.data?.topups_enabled ? '/account/wallet/topups/new' : '/account/wallet'}>{operating.data?.topups_enabled ? t.topup : t.wallet}</Link>
        <button className="button button-secondary" type="button" disabled={wallet.isFetching}
          onClick={() => { operation.reset(); void wallet.refetch() }}>{t.refreshBalance}</button>
      </>}
      <button type="button" className="button button-primary"
        disabled={disabled || operation.pending} onClick={confirmChange}>
        {operation.pending ? t.working : t.confirmChange}
      </button>
      <button type="button" className="button button-secondary" disabled={operation.pending} onClick={onEdit}>{t.back}</button>
    </aside>
  </div>
}
