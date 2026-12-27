import { useRef, useState } from 'react'
import { ArrowUpRight, CalendarCheck, CalendarDays, ClipboardCheck, LayoutDashboard, Wallet } from 'lucide-react'
import { Link, NavLink, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { assertSessionVersion, useSession } from '../account/session'
import { accountCopy } from '../account/copy'
import { useOperatingStatus } from '../catalog/api'
import type { Page } from '../catalog/api'
import { useHeadquarters } from '../content/api'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import { useCart } from '../rental/api'
import { moneyPost } from '../wallet/api'
import { Money } from '../wallet/Money'
import { DifferenceAmounts, RefundDeadline } from './ChangeAmounts'
import CancelBookingDialog from './CancelBookingDialog'
import { useBookingPage, useBookingRead, useBookingRefresh } from './api'
import type { Booking, BookingRevision, BookingSummary, CopyResult, Dashboard, QuoteSummary } from './api'
import {
  AgreementTerms, BookingAmount, BookingEmpty, BookingFetch, BookingFrame, BookingItems, BookingPagination, BookingPeriod,
  BookingState, BookingTime, ContactSummary, bookingError, useBookingAttempt, useBookingCopy, Recovery,
} from './ui'

function BookingNav() {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  return <nav className="booking-nav" aria-label={t.account}>
    <NavLink to="/account/overview" end>{t.overview}</NavLink>
    <NavLink to="/account/bookings" end>{t.bookings}</NavLink>
    <NavLink to="/account/quotes" end>{t.quotes}</NavLink>
    <NavLink to="/account/wallet" end>{t.wallet}</NavLink>
    <NavLink to="/account" end>{accountCopy[locale].profile}</NavLink>
  </nav>
}

export function CustomerDashboard() {
  const t = useBookingCopy()
  return <BookingFrame title={t.overview} intro={t.dashboardIntro} icon={LayoutDashboard}>
    <BookingNav /><DashboardContent />
  </BookingFrame>
}

function DashboardContent() {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const read = useBookingRead<Dashboard>('dashboard/')
  const dashboard = read.data
  if (read.isError || !dashboard) return <BookingFetch read={read} />
  const number = new Intl.NumberFormat(locale)
  return <div className="booking-stack">
    <div className="booking-metrics">
      <Link to="/account/bookings"><CalendarDays size={20} aria-hidden="true" /><span>{t.upcoming}</span><strong><bdi>{number.format(dashboard.upcoming)}</bdi></strong></Link>
      <Link to="/account/bookings"><CalendarCheck size={20} aria-hidden="true" /><span>{t.active}</span><strong><bdi>{number.format(dashboard.active)}</bdi></strong></Link>
      <Link to="/account/wallet"><Wallet size={20} aria-hidden="true" /><span>{t.balance}</span><strong><Money value={dashboard.wallet.available_minor} unit={dashboard.wallet} /></strong></Link>
    </div>
    <section className="booking-stack">
      <div className="booking-section-row"><h2>{t.recent}</h2><Link className="text-link" to="/account/bookings">{t.allBookings}<ArrowUpRight size={17} aria-hidden="true" /></Link></div>
      {dashboard.bookings.length > 0
        ? <BookingRows bookings={dashboard.bookings} />
        : <BookingEmpty to="/equipment">{t.emptyRecent}</BookingEmpty>}
    </section>
    <Link className="button button-secondary booking-list-link" to="/account/quotes"><ClipboardCheck size={18} aria-hidden="true" />{t.viewQuotes}</Link>
  </div>
}

export function BookingsList() {
  const t = useBookingCopy()
  return <BookingFrame title={t.bookings}><BookingNav /><BookingListContent /></BookingFrame>
}

function useListPage() {
  const [params, setParams] = useSearchParams()
  const value = Number(params.get('page'))
  return {
    page: Number.isSafeInteger(value) && value > 0 ? value : 1,
    setPage: (page: number) => setParams(page > 1 ? { page: String(page) } : {}),
  }
}

function BookingListContent() {
  const t = useBookingCopy()
  const { page, setPage } = useListPage()
  const read = useBookingPage<BookingSummary>('bookings/', page)
  if (read.isError || !read.data) return <><BookingFetch read={read} />
    {page > 1 && read.isError && <button className="button button-secondary" onClick={() => setPage(1)}>{t.back}</button>}</>
  return <div className="booking-stack">
    {read.data.results.length ? <BookingRows bookings={read.data.results} />
      : <BookingEmpty to="/equipment">{t.emptyBookings}</BookingEmpty>}
    <BookingPagination page={page} next={read.data.next} previous={read.data.previous} onPage={setPage} />
  </div>
}

function BookingRows({ bookings }: { bookings: BookingSummary[] }) {
  const t = useBookingCopy()
  return <ul className="booking-list">
    {bookings.map((booking) => <li key={booking.booking_id}>
      <Link className="booking-list-row" to={`/account/bookings/${booking.booking_id}`}>
        <span className="booking-list-icon"><CalendarDays size={21} aria-hidden="true" /></span>
        <div className="booking-list-main">
          <strong><bdi>#{booking.booking_id.slice(0, 8).toUpperCase()}</bdi></strong>
          <span><BookingTime value={booking.pickup_at} zone={booking.timezone} /> – <BookingTime value={booking.due_at} zone={booking.timezone} /></span>
        </div>
        <BookingState state={booking.state} />
        <div className="booking-list-amount"><strong><BookingAmount unit={booking} value={booking.rent_minor} /></strong><small>{t.rent}</small></div>
        <ArrowUpRight className="booking-list-arrow" size={19} aria-hidden="true" />
      </Link>
    </li>)}
  </ul>
}

export function QuotesList() {
  const t = useBookingCopy()
  return <BookingFrame title={t.quotes} icon={ClipboardCheck}><BookingNav /><QuotesContent /></BookingFrame>
}

function QuotesContent() {
  const t = useBookingCopy()
  const { page, setPage } = useListPage()
  const read = useBookingPage<QuoteSummary>('quotes/', page)
  const headquarters = useHeadquarters()
  if (read.isError || !read.data) return <><BookingFetch read={read} />
    {page > 1 && read.isError && <button className="button button-secondary" onClick={() => setPage(1)}>{t.back}</button>}</>
  return <div className="booking-stack">
    {read.data.results.length ? <ul className="booking-list">
      {read.data.results.map((quote) => <li key={quote.quote_id}>
        <Link className="booking-list-row" to={quote.booking_id ? `/account/bookings/${quote.booking_id}` : `/checkout/${quote.quote_id}`}>
          <span className="booking-list-icon"><ClipboardCheck size={21} aria-hidden="true" /></span>
          <div className="booking-list-main">
            <strong>{quote.channel === 'phone' ? t.phoneQuote : t.cartQuote}</strong>
            <span>{quote.booking_id || quote.expired || quote.cart_changed ? null : <>{t.expires} </>}
              <BookingTime value={quote.booking_id || quote.expired || quote.cart_changed ? quote.created_at : quote.expires_at} zone={headquarters.data?.hours.timezone} /></span>
          </div>
          {quote.booking_id ? <BookingState state="confirmed" /> : <span className="booking-tag">{quote.expired ? t.expired : quote.cart_changed ? t.outdatedQuote : t.pendingQuote}</span>}
          <div className="booking-list-amount"><strong><BookingAmount unit={quote} value={quote.rent_minor} /></strong><small>{t.rent}</small></div>
          <ArrowUpRight className="booking-list-arrow" size={19} aria-hidden="true" />
        </Link>
      </li>)}
    </ul> : <BookingEmpty to="/cart" label={t.backCart}>{t.emptyQuotes}</BookingEmpty>}
    <BookingPagination page={page} next={read.data.next} previous={read.data.previous} onPage={setPage} />
  </div>
}

export function BookingDetails({ cancelOnOpen = false }: { cancelOnOpen?: boolean }) {
  const id = useParams().id?.toLowerCase() ?? ''
  const t = useBookingCopy()
  return <BookingFrame title={t.bookingDetails} icon={CalendarCheck} back={{ to: '/account/bookings', label: t.bookings }}>
    <BookingDetailContent key={id} id={id} cancelOnOpen={cancelOnOpen} />
  </BookingFrame>
}

function BookingDetailContent({ id, cancelOnOpen }: { id: string; cancelOnOpen: boolean }) {
  const t = useBookingCopy()
  const read = useBookingRead<Booking>(`bookings/${encodeURIComponent(id)}/`)
  const operating = useOperatingStatus()
  const location = useLocation()
  const navigate = useNavigate()
  const [review, setReview] = useState(false)
  const result = location.state?.bookingResult
  const operation = useBookingAttempt(`change.${id}`, (booking) => {
    setReview(false)
    navigate(`/account/bookings/${id}`, { replace: true, state: {
      bookingResult: booking.state === 'cancelled' ? 'cancel' : 'amend',
    } })
  })
  function dismiss() {
    setReview(false)
    operation.reset()
    if (cancelOnOpen) navigate(`/account/bookings/${id}`, { replace: true })
  }
  const data = read.data
  if (read.isError || !data) return operation.attempt
    ? <Recovery operation={operation} /> : <BookingFetch read={read} />
  const { agreement } = data
  const allows = (action: string) => (result !== 'cancel' || data.state === 'cancelled') && data.available_actions.includes(action)
  return <div className="booking-stack">
    {result === 'confirmed' && <StatusMessage tone="success"><strong>{t.saved}</strong> · {t.savedIntro}</StatusMessage>}
    {result === 'amend' && <StatusMessage tone="success">{t.changed}</StatusMessage>}
    {result === 'cancel' && data.state === 'cancelled' && <StatusMessage tone="success">
      <strong>{t.cancelled}</strong>
      {data.difference && <> · {t.credit} <BookingAmount unit={data.difference} value={data.difference.wallet_credit_minor} /></>}
    </StatusMessage>}
    <div className="booking-quote-meta"><BookingState state={data.state} /></div>
    <div className="booking-layout">
      <div className="booking-stack">
        <BookingPeriod period={agreement} />
        {agreement.items.length > 0 && <BookingItems agreement={agreement} title={t.equipment} />}
        <ContactSummary agreement={agreement} />
        <AgreementTerms agreement={agreement} />
        <BookingHistory id={id} zone={agreement.timezone} />
      </div>
      <aside className="booking-card booking-payment">
        <div className="booking-card-heading"><h2><Wallet size={20} aria-hidden="true" />{t.summary}</h2></div>
        <dl className="booking-amounts">
          {data.state !== 'cancelled' && <>
            <div><dt>{t.rent}</dt><dd><BookingAmount unit={data} value={data.rent_minor} /></dd></div>
            <div><dt>{t.depositAgreement}</dt><dd><BookingAmount unit={data} value={data.deposit_minor} /></dd></div>
          </>}
          <div><dt>{t.revision}</dt><dd><bdi>{data.revision}</bdi></dd></div>
          <div><dt>{t.reference}</dt><dd className="booking-reference"><bdi>{data.booking_id.toUpperCase()}</bdi></dd></div>
        </dl>
        {data.difference && data.state === 'cancelled' && <section className="booking-stack">
          <h3>{t.cancelReceipt}</h3>
          <DifferenceAmounts difference={data.difference} amend={false} />
        </section>}
        {data.difference && data.state !== 'cancelled' && <section className="booking-stack">
          <h3>{t.financialChange}</h3>
          <DifferenceAmounts difference={data.difference} amend />
        </section>}
        {allows('cancel') && <RefundDeadline agreement={agreement} />}
        {operation.attempt && !review && <Recovery operation={operation} />}
        {!operation.attempt && allows('amend') && operating.data?.rentals_enabled && !operating.isError &&
          <Link className="button button-primary" to={`/account/bookings/${id}/amend`}>{t.amend}</Link>}
        {allows('copy') && <CopyBooking id={id} />}
        {allows('cancel') && !operation.attempt &&
          <button type="button" className="button button-secondary booking-danger" aria-haspopup="dialog"
            onClick={() => { operation.reset(); setReview(true) }}>{t.cancel}</button>}
        {(review || cancelOnOpen) && (allows('cancel') || operation.attempt) &&
          <CancelBookingDialog booking={data} operation={operation} onDismiss={dismiss} />}
        {allows('amend') && operating.isError && <BookingFetch read={operating} />}
      </aside>
    </div>
  </div>
}

function BookingHistory({ id, zone }: { id: string; zone: string }) {
  const t = useBookingCopy()
  const [open, setOpen] = useState(false)
  const [page, setPage] = useState(1)
  const read = useBookingRead<Page<BookingRevision>>(`bookings/${id}/revisions/?page=${page}`, open)
  return <details className="booking-card booking-terms" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>{t.history}</summary>
    {open && (read.isError || !read.data ? <BookingFetch read={read} /> : <>
      <ol className="booking-history">
        {read.data.results.map((revision) => <li key={revision.revision}>
          <div><strong>{t.actions[revision.action as keyof typeof t.actions] ?? t.history}</strong>
            <small><BookingTime value={revision.happened_at} zone={zone} /></small></div>
          <span>{t.revision} <bdi>{revision.revision}</bdi></span>
        </li>)}
      </ol>
      <BookingPagination page={page} next={read.data.next} previous={read.data.previous} onPage={setPage} />
    </>)}
  </details>
}

function CopyBooking({ id }: { id: string }) {
  const { locale } = usePreferences()
  const t = useBookingCopy()
  const { version } = useSession()
  const navigate = useNavigate()
  const refresh = useBookingRefresh()
  const [review, setReview] = useState(false)
  const cart = useCart()
  const [error, setError] = useState<unknown>()
  const [pending, setPending] = useState(false)
  const inFlight = useRef(false)
  const blocked = Boolean(cart.data?.lines.length || cart.data?.merge_count)

  async function run() {
    if (inFlight.current || !cart.data || blocked) return
    inFlight.current = true
    setPending(true)
    setError(undefined)
    try {
      assertSessionVersion(version)
      const result = await moneyPost<CopyResult>(`bookings/${id}/copy/`, locale, { cart_revision: cart.data.revision })
      assertSessionVersion(version)
      refresh()
      navigate('/cart', { state: { copiedBooking: result.copied_as_models ? 'models' : 'copied' } })
    } catch (failure) {
      setError(failure)
      refresh()
    } finally {
      inFlight.current = false
      setPending(false)
    }
  }

  return <div className="booking-copy">
    <button type="button" className="button button-secondary" aria-expanded={review} aria-controls="booking-copy-review"
      disabled={pending} onClick={() => setReview(!review)}>{review ? t.close : t.copy}</button>
    <div id="booking-copy-review" hidden={!review}>
      {review && <>
        <p className="muted">{t.copyIntro}</p>
        {blocked ? <><p role="status">{t.copyBlocked}</p><Link className="text-link" to="/cart">{t.backCart}</Link></>
          : cart.isError || !cart.data ? <BookingFetch read={cart} />
          : <button type="button" className="button button-primary" disabled={pending} onClick={() => void run()}>{pending ? t.working : t.copy}</button>}
        {!!error && !blocked && <StatusMessage tone="error">{bookingError(error, t)}</StatusMessage>}
      </>}
    </div>
  </div>
}
