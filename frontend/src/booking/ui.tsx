import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowLeft, CalendarDays, ChevronDown, ClipboardCheck, Clock3, PackageOpen, ShieldCheck } from 'lucide-react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { accountCopy } from '../account/copy'
import { useIdentityDetails } from '../account/api'
import { assertSessionVersion, restoreSession, useSession } from '../account/session'
import { localText } from '../catalog/api'
import { DateSpan, EquipmentPhoto, FetchState } from '../catalog/ui'
import type { EquipmentImage } from '../catalog/api'
import { StatusMessage } from '../feedback'
import { copy } from '../copy'
import PageMeta from '../PageMeta'
import { usePreferences } from '../preferences'
import { RequestError, useConnection } from '../requests'
import { isUncertain } from '../wallet/api'
import { Money } from '../wallet/Money'
import { savedAttempt, submitBooking, useBookingRefresh } from './api'
import type { Agreement, Attempt, Booking, Contact, Item, RentalSnapshot, Terms } from './api'
import { bookingCopy } from './copy'
import './booking.css'

export function useBookingCopy() {
  return bookingCopy[usePreferences().locale]
}

export function BookingFrame({ title, back, intro, children, icon: Icon = CalendarDays, className = '', checkout }: {
  title: string; back?: { to: string; label: string }; intro?: string; children: ReactNode
  icon?: typeof CalendarDays; className?: string; checkout?: boolean
}) {
  const t = useBookingCopy()
  const { status, version } = useSession()
  const online = useConnection()
  const { pathname } = useLocation()
  const { locale } = usePreferences()
  if (status === 'guest') return <Navigate to={`/login?next=${encodeURIComponent(pathname.replace(/\/+$/, '').toLowerCase())}`} replace />
  return <div className={`wrap inner-page booking-page ${className}`}>
    <PageMeta title={title} noIndex />
    {back && <Link className="booking-back" to={back.to}><ArrowLeft size={16} aria-hidden="true" />{back.label}</Link>}
    {checkout && <nav className="booking-steps" aria-label={t.confirmation}>
      <Link to="/cart">{copy[locale].cart}</Link>
      <span aria-hidden="true">/</span><span aria-current="step">{title}</span>
    </nav>}
    <header className="booking-heading">
      <span className="booking-emblem"><Icon size={25} aria-hidden="true" /></span>
      <div><h1>{title}</h1>{intro && <p>{intro}</p>}</div>
    </header>
    {!online ? <StatusMessage tone="error">{t.offline}</StatusMessage>
      : status === 'unavailable' ? <FetchState error={new Error(t.loadFailed)} retry={() => void restoreSession()} />
      : status !== 'active' && <FetchState />}
    {status === 'active' && <div key={version} hidden={!online}>{children}</div>}
  </div>
}

export function BookingTime({ value, zone, timeOnly = false, seconds = false }: {
  value: string; zone?: string | null; timeOnly?: boolean; seconds?: boolean
}) {
  const { locale } = usePreferences()
  return <bdi><time dateTime={value}>{new Intl.DateTimeFormat(locale, {
    dateStyle: timeOnly ? undefined : 'medium', timeStyle: seconds ? 'medium' : 'short', timeZone: zone ?? undefined,
  }).format(new Date(value))}</time></bdi>
}

type Period = Pick<Agreement, 'start_date' | 'end_date' | 'days' | 'timezone' | 'pickup_starts_at' | 'pickup_ends_at' | 'return_due_at'>
export function BookingPeriod({ period, title }: { period: Period; title?: string }) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const date = new Intl.DateTimeFormat(locale, { dateStyle: 'full', timeZone: 'UTC' })
  return <section className="booking-card booking-period">
    <div className="booking-card-heading">
      <h2><CalendarDays size={19} aria-hidden="true" />{title ?? t.period}</h2>
      <span className="booking-tag"><bdi>{new Intl.NumberFormat(locale).format(period.days)}</bdi> {t.days}</span>
    </div>
    <div className="booking-date-grid">
      <div><span>{t.pickup}</span><strong><bdi>{date.format(new Date(period.start_date))}</bdi></strong>
        <small><BookingTime value={period.pickup_starts_at} zone={period.timezone} timeOnly /> – <BookingTime value={period.pickup_ends_at} zone={period.timezone} timeOnly /></small>
      </div>
      <div><span>{t.return}</span><strong><bdi>{date.format(new Date(period.end_date))}</bdi></strong>
        <small><BookingTime value={period.return_due_at} zone={period.timezone} timeOnly /></small>
      </div>
    </div>
    <p className="booking-timezone"><Clock3 size={14} aria-hidden="true" />{t.timezone}</p>
  </section>
}

export function BookingAmount({ value, unit }: { value: string; unit: { currency: string; currency_exponent: number } }) {
  return <Money value={value} unit={{ currency: unit.currency, exponent: unit.currency_exponent }} />
}

export function BookingItemPhoto({ photo }: { photo?: EquipmentImage | null }) {
  return <span className="booking-item-image" aria-hidden="true">
    {photo ? <EquipmentPhoto key={photo.url} photo={photo} /> : <PackageOpen size={20} />}
  </span>
}

export function BookingItems({ agreement, title, showAvailability }: {
  agreement: RentalSnapshot; title: string; showAvailability?: boolean
}) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const number = new Intl.NumberFormat(locale)
  return <section className="booking-card">
    <div className="booking-card-heading"><h2><PackageOpen size={20} aria-hidden="true" />{title}</h2></div>
    <ul className="booking-items">
      {agreement.items.map((item) => {
        const label = itemName(item, locale)
        const availability = item.availability === 'available' ? t.checked : item.availability === 'unavailable' ? t.unavailable : t.unverified
        return <li key={item.line_key ?? `${item.cart_line}:${item.model}`}>
          <div className="booking-item-main">
            <BookingItemPhoto photo={item.card_image} />
            <div className="booking-item-label">
              {item.package && <small><bdi>{item.package_labels ? localText(item.package_labels, locale) : item.package}</bdi></small>}
              <strong><bdi>{label}</bdi></strong>
              <small>{t.quantity} <bdi>{number.format(item.quantity)}</bdi></small>
            </div>
            {item.rent_minor !== undefined && <div className="booking-line-amount">
              <BookingAmount value={item.rent_minor} unit={agreement} />
              {item.deposit_minor !== undefined && <small>{t.depositAgreement} <BookingAmount value={item.deposit_minor} unit={agreement} /></small>}
            </div>}
          </div>
          {showAvailability && <span className={`booking-availability booking-availability-${item.availability}`}>{availability}</span>}
          {Boolean(item.model_terms) && <details className="booking-item-rates">
            <summary>{t.modelTerms}<span className="sr-only"> {label}</span></summary>
            <SavedTerms terms={item.model_terms} />
          </details>}
          {!!item.segments?.length && <details className="booking-item-rates"><summary>{t.includedRates}</summary>
            <ul>{item.segments.map((segment, index) => <li key={index}><DateSpan start={segment.start_date} end={segment.end_date} />
              <span><bdi>×{number.format(segment.quantity)}</bdi> · <BookingAmount value={segment.daily_minor} unit={agreement} /></span></li>)}</ul>
          </details>}
        </li>
      })}
    </ul>
  </section>
}

export function itemName(item: Item, locale: 'ar' | 'en') {
  return (item.names && localText(item.names, locale)) || item.model
}

export function AgreementTerms({ agreement }: { agreement: Agreement }) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  return <details className="booking-card booking-terms">
    <summary><ShieldCheck size={19} aria-hidden="true" />{t.terms}<ChevronDown size={18} aria-hidden="true" /></summary>
    <div>
      {agreement.policy_id !== null && <p className="muted">{t.termsVersion} <bdi>{agreement.policy_id}</bdi></p>}
      <SavedTerms terms={agreement.terms} />
      {!!agreement.cancellation?.grace_minutes && <>
        <p>{t.graceRule(new Intl.NumberFormat(locale).format(agreement.cancellation.grace_minutes))}</p>
        <p>{t.graceScope}</p>
      </>}
      {agreement.cancellation && <p>{t.cancellationRule(new Intl.NumberFormat(locale).format(agreement.cancellation.full_refund_before_hours))}</p>}
      <p>{t.lateRule}</p>
      <Link className="text-link" to="/rental-policy">{t.policy}</Link>
    </div>
  </details>
}

function SavedTerms({ terms }: { terms: unknown }) {
  const { locale } = usePreferences()
  if (typeof terms === 'string') return <p className="booking-saved-text">{terms}</p>
  if (!terms || typeof terms !== 'object') return null
  const texts = terms as Record<string, unknown>
  const value = texts[locale] || texts.en || texts.ar
  return typeof value === 'string' ? <p className="booking-saved-text" dir="auto">{value}</p> : null
}

export function ContactSummary({ agreement }: { agreement: Terms }) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const a = accountCopy[locale]
  const contact: Contact = agreement.contact
  return <section className="booking-card">
    <div className="booking-card-heading"><h2><ClipboardCheck size={19} aria-hidden="true" />{t.contactTitle}</h2></div>
    <dl className="booking-contact">
      <div><dt>{t.kind}</dt><dd>{agreement.kind === 'organization' ? t.organization : t.personal}</dd></div>
      {agreement.organization_name && <div><dt>{a.organization}</dt><dd><bdi>{agreement.organization_name}</bdi></dd></div>}
      <div><dt>{t.contactName}</dt><dd><bdi>{contact.name}</bdi></dd></div>
      <div><dt>{a.phone}</dt><dd><bdi>{contact.phone}</bdi></dd></div>
      <div><dt>{a.email}</dt><dd><bdi>{contact.email}</bdi></dd></div>
    </dl>
  </section>
}

export function BookingFetch({ read }: { read: { error: Error | null; refetch: () => unknown } }) {
  const t = useBookingCopy()
  return <FetchState error={read.error ? new Error(bookingError(read.error, t)) : null} retry={() => { void read.refetch() }} />
}

export function BookingState({ state }: { state: string }) {
  const t = useBookingCopy()
  return <span className={`booking-tag booking-state-${state}`}>{t.states[state as keyof typeof t.states] ?? t.state}</span>
}

export function BookingEmpty({ children, to, label }: { children: ReactNode; to?: string; label?: string }) {
  const t = useBookingCopy()
  return <div className="booking-card booking-empty">
    <PackageOpen size={29} aria-hidden="true" /><p>{children}</p>
    {to && <Link className="button button-secondary" to={to}>{label ?? t.browse}</Link>}
  </div>
}

export function BookingPagination({ page, next, previous, onPage }: {
  page: number; next: string | null; previous: string | null; onPage: (page: number) => void
}) {
  const t = useBookingCopy()
  if (!next && !previous) return null
  return <nav className="booking-pagination" aria-label={t.page}>
    <button type="button" className="button button-secondary" disabled={!previous} onClick={() => onPage(page - 1)}>{t.previous}</button>
    <span aria-live="polite">{t.page} <bdi>{page}</bdi></span>
    <button type="button" className="button button-secondary" disabled={!next} onClick={() => onPage(page + 1)}>{t.next}</button>
  </nav>
}

export function bookingError(error: unknown, t: ReturnType<typeof useBookingCopy>) {
  if (!(error instanceof RequestError)) return t.loadFailed
  switch (error.code) {
    case 'capacity_unavailable': return t.unavailable
    case 'verification_unavailable': return t.unverified
    case 'commercial_operations_disabled': return t.closed
    case 'quote_changed': return t.quoteChanged
    case 'quote_consumed': return t.quoteUsed
    case 'change_preview_changed': case 'change_preview_expired': return t.changeChanged
    case 'phone_required': return t.accountPhone
    case 'insufficient_funds': return t.insufficient
    case 'booking_copy_unavailable': return t.copyUnavailable
    case 'booking_copy_too_many_choices': return t.copyLimit
  }
  if (error.status === 404 || error.status === 403) return t.missing
  if (error.status === 409) return t.conflict
  if (error.status === 429) return t.limited
  if (error.status === 400) return t.invalid
  return t.loadFailed
}

export function useExpired(expires?: string) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!expires) return
    const deadline = Date.parse(expires)
    if (!Number.isFinite(deadline)) return
    let timer: number
    function schedule() {
      const remaining = deadline - Date.now()
      timer = window.setTimeout(() => {
        const current = Date.now()
        if (current >= deadline) setNow(current)
        else schedule()
      }, Math.min(Math.max(0, remaining) + 10, 2_147_483_647))
    }
    schedule()
    return () => window.clearTimeout(timer)
  }, [expires])
  return expires !== undefined && Date.parse(expires) <= now
}

export function useBookingAttempt(scope: string, onSuccess: (booking: Booking) => void) {
  const { locale } = usePreferences()
  const { version } = useSession()
  const identity = useIdentityDetails(locale)
  const refresh = useBookingRefresh()
  const storage = identity.data ? `rentiva.booking.${identity.data.id}.${scope}` : null
  const [attemptState, setAttempt] = useState<{ storage: string; attempt: Attempt | null }>()
  const [error, setError] = useState<unknown>()
  const [pending, setPending] = useState(false)
  const inFlight = useRef(false)
  const attempt = storage ? attemptState?.storage === storage ? attemptState.attempt : savedAttempt(storage) : null

  async function run(next: Attempt, resume: boolean) {
    if (inFlight.current || !storage) return
    inFlight.current = true
    setPending(true)
    setError(undefined)
    try {
      assertSessionVersion(version)
      sessionStorage.setItem(storage, JSON.stringify(next))
      setAttempt({ storage, attempt: next })
      const booking = await submitBooking(next, locale, resume)
      sessionStorage.removeItem(storage)
      setAttempt({ storage, attempt: null })
      assertSessionVersion(version)
      refresh()
      onSuccess(booking)
    } catch (failure) {
      if (!isUncertain(failure) && failure instanceof RequestError && ![401, 403, 429].includes(failure.status)) {
        sessionStorage.removeItem(storage)
        setAttempt({ storage, attempt: null })
      }
      setError(failure)
      refresh()
    } finally {
      inFlight.current = false
      setPending(false)
    }
  }
  return { attempt, error, pending, identity, ready: Boolean(storage), run, reset: () => setError(undefined) }
}

export function Recovery({ operation }: { operation: ReturnType<typeof useBookingAttempt> }) {
  const t = useBookingCopy()
  const id = useId()
  if (!operation.attempt) return null
  const attempt = operation.attempt
  const restricted = operation.error instanceof RequestError && [401, 403, 429].includes(operation.error.status)
  return <div className="booking-recovery">
    <p id={id} role="status">{operation.pending ? t.working : t.unknown}</p>
    {restricted && <StatusMessage tone="error">{bookingError(operation.error, t)}</StatusMessage>}
    {!operation.pending && <button type="button" className="button button-primary" aria-describedby={id}
      onClick={() => void operation.run(attempt, true)}>{t.recovering}</button>}
  </div>
}
