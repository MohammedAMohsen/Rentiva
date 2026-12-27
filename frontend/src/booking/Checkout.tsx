import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { CircleCheck, ClipboardCheck, Wallet } from 'lucide-react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useIdentityDetails, useProfile } from '../account/api'
import type { Identity, Profile } from '../account/api'
import { accountCopy } from '../account/copy'
import { AccountField, EmailField, fields } from '../account/forms'
import { assertSessionVersion, useSession } from '../account/session'
import { useOperatingStatus } from '../catalog/api'
import { FetchState } from '../catalog/ui'
import ConfirmationDialog from '../ConfirmationDialog'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import { useCart } from '../rental/api'
import { RequestError } from '../requests'
import { moneyPost } from '../wallet/api'
import type { Balance } from '../wallet/api'
import { problemAmount, problemFields, problemPreview, useBookingRead, useBookingRefresh } from './api'
import type { Quote, RentalSnapshot, Terms } from './api'
import { QuoteCancellationTerms, standardRefundDeadline } from './ChangeAmounts'
import {
  AgreementTerms, BookingAmount, BookingFrame, BookingItems, BookingPeriod, BookingTime, ContactSummary, Recovery,
  bookingError, useBookingAttempt, useBookingCopy, useExpired,
} from './ui'

export function StartCheckout() {
  const t = useBookingCopy()
  return <BookingFrame title={t.contactTitle} intro={t.contactIntro} icon={ClipboardCheck} checkout>
    <QuoteContact />
  </BookingFrame>
}

function QuoteContact() {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const identity = useIdentityDetails(locale)
  const profile = useProfile(locale)
  const cart = useCart()
  const [params] = useSearchParams()
  const pending = cart.data?.pending_quote
  const completed = cart.data?.completed_booking_id
  const editId = pending && params.get('edit') === pending.quote_id ? pending.quote_id : null
  const saved = useBookingRead<Quote>(`quotes/${editId ?? ''}/`, Boolean(editId))
  if ((pending && !editId) || completed) return <section className="booking-card booking-notice booking-notice-pending">
    <ClipboardCheck size={23} aria-hidden="true" />
    <div><h2>{pending ? t.pendingTitle : t.completedCart}</h2>
      <p className="muted">{pending ? t.pendingIntro : t.completedCartIntro}</p></div>
    <Link className="button button-primary" to={pending ? `/checkout/${pending.quote_id}` : `/account/bookings/${completed}`}>
      {pending ? t.resumeQuote : t.bookingDetails}</Link>
  </section>
  if (editId && (saved.isError || !saved.data)) return <FetchState error={saved.error} retry={() => void saved.refetch()} />
  const readError = identity.error ?? profile.error ?? cart.error
  if (readError || !identity.data || !profile.data || !cart.data) {
    return <FetchState error={readError} retry={() => { void identity.refetch(); void profile.refetch(); void cart.refetch() }} />
  }
  const preview = cart.data.preview
  if (!cart.data.lines.length && !cart.data.merge_count) return <section className="booking-card booking-notice booking-notice-blocked">
    <StatusMessage tone="info">{t.emptyCheckout}</StatusMessage>
    <Link className="button button-secondary" to="/equipment">{t.browse}</Link>
  </section>
  if (!preview || !('items' in preview) || !preview.items.length || cart.data.merge_count
    || preview.items.some((item) => item.availability !== 'available')) return <section className="booking-card booking-notice booking-notice-blocked">
    <StatusMessage tone="error">{t.checkCart}</StatusMessage>
    <Link className="button button-secondary" to="/cart">{t.backCart}</Link>
  </section>
  return <ContactForm key={editId ?? cart.data.revision} identity={identity.data} profile={profile.data}
    preview={preview as RentalSnapshot} revision={cart.data.revision} savedQuote={editId ? saved.data : undefined} />
}

function ContactForm({ identity, profile, preview, revision, savedQuote }: {
  identity: Identity; profile: Profile; preview: RentalSnapshot; revision: number; savedQuote?: Quote
}) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const a = accountCopy[locale]
  const navigate = useNavigate()
  const { version } = useSession()
  const refresh = useBookingRefresh()
  const submitting = useRef(false)
  const [kind, setKind] = useState<Terms['kind']>(savedQuote?.agreement.kind ?? 'personal')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<unknown>()

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting.current || !profile.phone) return
    const data = new FormData(event.currentTarget)
    const { name, phone, email, organization_name } = fields(data, 'name', 'phone', 'email', 'organization_name')
    const agreement = { kind, contact: { name: name.trim(), phone: phone.trim(), email: email.trim() },
      ...(kind === 'organization' ? { organization_name: organization_name.trim() } : {}) }
    submitting.current = true
    setPending(true)
    setError(undefined)
    try {
      assertSessionVersion(version)
      const quote = await moneyPost<Quote>('cart/quote/', locale, {
        revision, agreement, renew_quote_id: savedQuote?.quote_id,
      })
      assertSessionVersion(version)
      refresh()
      navigate(quote.booking_id ? `/account/bookings/${quote.booking_id}` : `/checkout/${quote.quote_id}`)
    } catch (failure) {
      setError(failure)
      if (failure instanceof RequestError && failure.status === 409) refresh()
    } finally {
      submitting.current = false
      setPending(false)
    }
  }

  const invalid = problemFields(error)
  const contactErrors = 'contact' in invalid && invalid.contact && typeof invalid.contact === 'object' ? invalid.contact : {}
  const changed = error instanceof RequestError && error.status === 409
  return <div className="booking-layout">
    <form className="booking-card account-form booking-form" onSubmit={(event) => void submit(event)}>
      <fieldset className="booking-form-fields" disabled={pending}>
        <legend>{t.kind}</legend>
        <div className="booking-kind">
          <label><input type="radio" name="kind" checked={kind === 'personal'} onChange={() => setKind('personal')} />{t.personal}</label>
          <label><input type="radio" name="kind" checked={kind === 'organization'} onChange={() => setKind('organization')} />{t.organization}</label>
        </div>
        {kind === 'organization' && <AccountField label={a.organization} name="organization_name" maxLength={200}
          dir="auto" required autoComplete="organization" defaultValue={savedQuote?.agreement.organization_name ?? profile.organization_name}
          error={'organization_name' in invalid ? { field: 'organization_name', text: a.invalidOrganization } : undefined} />}
        <AccountField label={t.contactName} name="name" required maxLength={300} dir="auto" autoComplete="name" defaultValue={savedQuote?.agreement.contact.name || identity.full_name}
          error={'name' in contactErrors ? { field: 'name', text: a.invalidName } : undefined} />
        <div className="account-fields-pair">
          <AccountField label={a.phone} name="phone" type="tel" required maxLength={16} dir="ltr" autoComplete="tel" defaultValue={savedQuote?.agreement.contact.phone || profile.phone}
            error={'phone' in contactErrors ? { field: 'phone', text: a.invalidPhone } : undefined} />
          <EmailField label={a.email} defaultValue={savedQuote?.agreement.contact.email || identity.email} error={'email' in contactErrors ? { field: 'email', text: a.invalidEmail } : undefined} />
        </div>
      </fieldset>
      {!profile.phone && <><StatusMessage tone="error">{t.accountPhone}</StatusMessage><Link className="text-link" to="/account">{t.editProfile}</Link></>}
      {!!error && <StatusMessage tone="error">{bookingError(error, t)}</StatusMessage>}
      {changed && <Link className="text-link" to="/cart">{t.cartFix}</Link>}
      <div className="booking-form-actions">
        <button className="button button-primary" type="submit" disabled={pending || !profile.phone}>{pending ? t.preparingQuote : savedQuote ? t.renewQuote : t.prepareQuote}</button>
        <Link className="button button-secondary" to="/cart">{t.backCart}</Link>
      </div>
    </form>
    <BookingPeriod period={preview} />
  </div>
}

export default function Checkout() {
  const id = useParams().id?.toLowerCase() ?? ''
  const t = useBookingCopy()
  return <BookingFrame title={t.reviewQuote} intro={t.quoteIntro} icon={ClipboardCheck} checkout>
    <QuoteReview key={id} id={id} />
  </BookingFrame>
}

function QuoteReview({ id }: { id: string }) {
  const t = useBookingCopy()
  const read = useBookingRead<Quote>(`quotes/${encodeURIComponent(id)}/`)
  if (read.isError || !read.data) return <FetchState error={read.error ? new Error(bookingError(read.error, t)) : null}
    retry={() => void read.refetch()} />
  return <ReviewedQuote quote={read.data} />
}

function ReviewedQuote({ quote }: { quote: Quote }) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const navigate = useNavigate()
  const { version } = useSession()
  const refresh = useBookingRefresh()
  const renewing = useRef(false)
  const [reviewedQuote, setReviewedQuote] = useState<Quote>()
  const [renewingQuote, setRenewingQuote] = useState(false)
  const [renewError, setRenewError] = useState<unknown>()
  const wallet = useBookingRead<Balance>('wallet/')
  const operating = useOperatingStatus()
  const profile = useProfile(locale)
  const operation = useBookingAttempt(`quote.${quote.quote_id}`, (result) =>
    navigate(`/account/bookings/${result.booking_id}`, { replace: true, state: { bookingResult: 'confirmed' } }))
  const agreement = quote.agreement
  const expired = useExpired(quote.expires_at) || quote.expired
  const error = operation.error
  const conflict = error instanceof RequestError ? error.code : undefined
  const refreshRequired = conflict === 'quote_changed' || conflict === 'capacity_unavailable'
  const outdated = quote.cart_changed || quote.superseded
  const consumed = conflict === 'quote_consumed' || Boolean(quote.booking_id)
  const required = BigInt(quote.rent_minor) + BigInt(quote.deposit_minor)
  const available = wallet.data && (wallet.data.currency === quote.currency || !wallet.data.currency)
    ? BigInt(wallet.data.available_minor) : null
  const missing = available !== null && available < required ? required - available : 0n
  const shortfall = missing > 0n ? missing.toString() : available === null ? problemAmount(error) : null
  const enabled = operating.data?.rentals_enabled === true && !operating.isError
  const profilePhone = Boolean(profile.data?.phone) && !profile.isError
  const quotePhone = Boolean(agreement.contact.phone)
  const needsQuote = profilePhone && !quotePhone
  const canConfirm = enabled && profilePhone && quotePhone && !expired && !outdated && !refreshRequired && !consumed && !shortfall
    && !wallet.isError && (required === 0n || available !== null) && operation.ready
  const checked = problemPreview(error)
  async function renew() {
    if (renewing.current) return
    renewing.current = true
    setRenewingQuote(true)
    setRenewError(undefined)
    try {
      assertSessionVersion(version)
      const updated = await moneyPost<Quote>('cart/quote/', locale, {
        revision: quote.revision, renew_quote_id: quote.quote_id,
        agreement: {
          kind: agreement.kind, contact: { ...agreement.contact, phone: agreement.contact.phone || profile.data?.phone },
          organization_name: agreement.organization_name ?? undefined,
        },
      })
      assertSessionVersion(version)
      refresh()
      operation.reset()
      navigate(`/checkout/${updated.quote_id}`, { replace: true })
    } catch (failure) {
      setRenewError(failure)
      refresh()
    } finally {
      renewing.current = false
      setRenewingQuote(false)
    }
  }

  return <>
    <div className="booking-quote-meta">
      <a className="text-link booking-payment-jump" href="#quote-payment">{t.payment}</a>
      <span className="booking-tag">{quote.channel === 'phone' ? t.phoneQuote : t.cartQuote}</span>
      {consumed ? <span className="booking-tag booking-state-confirmed">{t.states.confirmed}</span> : expired || outdated
        ? <span className="booking-tag booking-state-cancelled">{quote.superseded ? t.replacedQuote : quote.cart_changed ? t.outdatedQuote : t.expired}</span>
        : <span>{t.expires} <BookingTime value={quote.expires_at} zone={agreement.timezone} /></span>}
    </div>
    <div className="booking-layout">
      <div className="booking-stack">
        <BookingPeriod period={agreement} />
        <BookingItems title={t.selections} agreement={agreement} showAvailability />
        {checked && <BookingItems title={t.latestCheck} agreement={checked} showAvailability />}
        <ContactSummary agreement={agreement} />
        <AgreementTerms agreement={agreement} />
      </div>
      <aside className="booking-card booking-payment" id="quote-payment" aria-labelledby="quote-payment-title">
        <div className="booking-card-heading"><h2 id="quote-payment-title"><Wallet size={20} aria-hidden="true" />{t.payment}</h2></div>
        <dl className="booking-amounts">
          <div><dt>{t.rent}</dt><dd><BookingAmount unit={quote} value={quote.rent_minor} /></dd></div>
          <div><dt>{t.deposit}</dt><dd><BookingAmount unit={quote} value={quote.deposit_minor} /></dd></div>
          <div className="booking-amount-total"><dt>{t.required}</dt><dd><BookingAmount unit={quote} value={required.toString()} /></dd></div>
          {available !== null && <div><dt>{t.balance}</dt><dd><BookingAmount unit={quote} value={available.toString()} /></dd></div>}
          {available !== null && !shortfall && !consumed && !expired && !outdated && <div><dt>{t.after}</dt><dd><BookingAmount unit={quote} value={(available - required).toString()} /></dd></div>}
          {shortfall && !consumed && !expired && !outdated && <div className="booking-shortfall"><dt>{t.shortfall}</dt><dd><BookingAmount unit={quote} value={shortfall} /></dd></div>}
        </dl>
        {operation.attempt ? <Recovery operation={operation} /> : <>
          {!!error && <StatusMessage tone="error">{bookingError(error, t)}</StatusMessage>}
          {!!renewError && <StatusMessage tone="error">{bookingError(renewError, t)}</StatusMessage>}
          {(wallet.isError || profile.isError || operating.isError) && <FetchState error={new Error(t.loadFailed)}
            retry={() => { void wallet.refetch(); void profile.refetch(); void operating.refetch() }} />}
          {consumed ? <Link className="button button-primary" to={quote.booking_id ? `/account/bookings/${quote.booking_id}` : '/account/bookings'}>{quote.booking_id ? t.bookingDetails : t.bookings}</Link>
            : expired || outdated || refreshRequired || needsQuote ? quote.channel === 'cart'
              ? outdated || conflict === 'capacity_unavailable'
                ? <Link className="button button-secondary" to={quote.superseded && !quote.cart_changed ? '/cart/checkout' : '/cart'}>
                  {quote.superseded && !quote.cart_changed ? t.resumeQuote : t.backCart}</Link>
                : !profilePhone && profile.data ? <>
                  <StatusMessage tone="error">{t.accountPhone}</StatusMessage>
                  <Link className="button button-secondary" to="/account">{t.editProfile}</Link>
                </> : <button className="button button-primary" type="button" disabled={renewingQuote || !profilePhone}
                  onClick={() => void renew()}>{renewingQuote ? t.working : t.renewQuote}</button>
              : <p className="muted">{needsQuote ? t.savedPhone : t.phoneRefresh}</p>
              : <>
                <p className="booking-payment-effect"><CircleCheck size={19} aria-hidden="true" />
                  <span>{t.paymentEffect}{quote.channel === 'cart' && <small>{t.cartOnConfirm}</small>}</span></p>
                {!profilePhone && profile.data && <><p className="field-error">{t.accountPhone}</p><Link className="text-link" to="/account">{t.editProfile}</Link></>}
                {operating.data && !enabled && <p className="field-error">{t.closed}</p>}
                {shortfall ? <>
                  <Link className="button button-primary" to={operating.data?.topups_enabled ? '/account/wallet/topups/new' : '/account/wallet'}>
                    {operating.data?.topups_enabled ? t.topup : t.wallet}</Link>
                  <p className="muted">{t.topupHint}</p>
                  <button className="button button-secondary" type="button" disabled={wallet.isFetching}
                    onClick={() => { operation.reset(); void wallet.refetch() }}>{t.refreshBalance}</button>
                </> : <button className="button button-primary" type="button" aria-haspopup="dialog" disabled={!canConfirm || operation.pending}
                  onClick={() => setReviewedQuote(quote)}>{operation.pending ? t.working : t.confirm}</button>}
                <p className="booking-recheck muted">{t.recheck}</p>
                {quote.channel === 'cart' && <Link className="text-link booking-edit-agreement"
                  to={`/cart/checkout?edit=${quote.quote_id}`}>{t.editAgreement}</Link>}
              </>}
        </>}
      </aside>
    </div>
    {reviewedQuote && <QuoteConfirmation quote={reviewedQuote}
      canConfirm={canConfirm && reviewedQuote === quote}
      onDismiss={() => setReviewedQuote(undefined)}
      onConfirm={() => {
        if (!canConfirm || reviewedQuote !== quote || Date.parse(quote.expires_at) <= Date.now()) return
        setReviewedQuote(undefined)
        void operation.run({
          action: 'booking_confirm', key: crypto.randomUUID(),
          quote_id: quote.quote_id, revision: quote.revision,
        }, false)
      }} />}
  </>
}

function QuoteConfirmation({ quote, canConfirm, onDismiss, onConfirm }: {
  quote: Quote; canConfirm: boolean; onDismiss: () => void; onConfirm: () => void
}) {
  const t = useBookingCopy()
  const [acceptedAfterDeadline, setAcceptedAfterDeadline] = useState<boolean>()
  const { agreement } = quote
  const deadline = agreement.cancellation?.grace_minutes
    ? agreement.pickup_starts_at : standardRefundDeadline(agreement)
  const passedDeadline = useExpired(deadline)
  const accepted = passedDeadline === acceptedAfterDeadline
  const required = BigInt(quote.rent_minor) + BigInt(quote.deposit_minor)
  return <ConfirmationDialog title={t.confirmFinal} description={t.paymentEffect}
    confirm={t.confirmPay} dismiss={t.backToQuote} intent="primary" disabled={!accepted || !canConfirm}
    onConfirm={() => {
      const afterDeadlineNow = deadline !== undefined && Date.parse(deadline) <= Date.now()
      if (accepted && canConfirm && afterDeadlineNow === acceptedAfterDeadline) onConfirm()
    }} onDismiss={onDismiss}>
    <dl className="booking-amounts">
      <div><dt>{t.rent}</dt><dd><BookingAmount unit={quote} value={quote.rent_minor} /></dd></div>
      <div><dt>{t.deposit}</dt><dd><BookingAmount unit={quote} value={quote.deposit_minor} /></dd></div>
      <div className="booking-amount-total"><dt>{t.required}</dt><dd><BookingAmount unit={quote} value={required.toString()} /></dd></div>
    </dl>
    <QuoteCancellationTerms agreement={quote.agreement} />
    {canConfirm ? <label className="booking-confirm-acknowledgment">
      <input type="checkbox" required checked={accepted} onChange={(event) => setAcceptedAfterDeadline(event.target.checked ? passedDeadline : undefined)} />
      <span>{t.acceptConfirmation}</span>
    </label> : <StatusMessage tone="error">{t.confirmReviewAgain}</StatusMessage>}
  </ConfirmationDialog>
}
