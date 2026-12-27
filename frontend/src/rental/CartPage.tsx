import { useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { CalendarDays, ChevronDown, ClipboardCheck, PackageOpen, RefreshCw, ShoppingCart, Trash2 } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { localText, queryString } from '../catalog/api'
import type { DateRange } from '../catalog/api'
import { DateForm, EquipmentPhoto, FetchState, Forward } from '../catalog/ui'
import { copy } from '../copy'
import PageMeta from '../PageMeta'
import { discoveryCopy } from '../discovery/copy'
import { usePreferences } from '../preferences'
import { cartDates, cartRevision, formatMinorMoney, retainedLines, useCart, useCartEdit } from './api'
import type { CartLine, CartPricing } from './api'
import { rentalCopy } from './copy'
import { AssistantLink } from './links'
import { CartEditMessage, DateSpan, UnitAmount } from './selection'
import { CartMergeReview } from './CartMerge'
import { accountCopy } from '../account/copy'
import { restoreSession, useSession } from '../account/session'
import { bookingCopy } from '../booking/copy'
import { StatusMessage } from '../feedback'
import ConfirmationDialog from '../ConfirmationDialog'
import './rental.css'
import './cart.css'

function LinePricing({ item, pricing }: { item: CartPricing['items'][number]; pricing: CartPricing }) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const number = new Intl.NumberFormat(locale)
  const daily = formatMinorMoney(item.daily_minor, pricing.currency, pricing.currency_exponent, locale)
  return <div className="line-pricing">
    <p>{g.dailyRate} <UnitAmount amount={daily} /></p>
    <p className={`availability availability-${item.availability}`}>{g.availability[item.availability]}</p>
    {item.availability === 'unavailable' && item.verified_model_quantity !== null
      && item.verified_model_quantity < item.requested_model_quantity
      && <p className="muted">{t.unitsVerified(number.format(item.verified_model_quantity))}</p>}
  </div>
}

function CartLineEditor({ line, pricing, locked, dates, error, onSave, onRemove }: {
  line: CartLine; pricing?: CartPricing; locked: boolean; dates: Partial<DateRange>; error?: Error | null
  onSave: (quantity: number, excludedOptional?: string[]) => void; onRemove: () => void
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const number = new Intl.NumberFormat(locale)
  const [quantity, setQuantity] = useState(String(line.quantity))
  const [excluded, setExcluded] = useState(line.excluded_optional)
  const errorId = useId()
  const d = discoveryCopy[locale]
  const label = (line.labels && localText(line.labels, locale)) || line.model || line.package
  const changed = Number(quantity) !== line.quantity || JSON.stringify(excluded) !== JSON.stringify(line.excluded_optional)
  const preview = pricing?.items.filter((item) => item.cart_line === line.id) ?? []
  const detailPath = line.package ? `/packages/${line.package}` : `/equipment/${line.model}`
  const image = line.package ? line.components.find((part) => part.essential && part.card_image)?.card_image : line.card_image

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (changed && !locked) onSave(Number(quantity), line.package ? excluded : undefined)
  }

  return <li className="cart-line">
    <div className="cart-thumb" aria-hidden="true">
      {line.package && !image ? <PackageOpen size={30} /> : <EquipmentPhoto key={image?.url} photo={image ?? null} />}
    </div>
    <div className="cart-line-content">
      <div className="cart-line-head">
        <h3>{line.labels ? <Link to={`${detailPath}${queryString(dates)}`}><bdi>{label}</bdi></Link> : <bdi>{label}</bdi>}</h3>
        <button type="button" className="icon-button cart-remove" aria-label={`${t.remove} ${label}`} title={t.remove}
          disabled={locked} onClick={onRemove}><Trash2 size={18} aria-hidden="true" /></button>
      </div>
      {line.model && pricing && preview[0] && <LinePricing item={preview[0]} pricing={pricing} />}
      <form onSubmit={save} className="cart-line-edit">
        <div className="cart-line-actions">
          <label className="cart-quantity"><span>{g.quantity}</span>
            <span className="date-field field-shell"><input aria-label={`${g.quantity} ${label}`} type="number" min="1" max="2147483647" step="1" required
              aria-describedby={error ? errorId : undefined}
              disabled={locked} value={quantity} onChange={(event) => setQuantity(event.target.value)} /></span>
          </label>
          {changed && <button className="button button-secondary" type="submit" disabled={locked}>{t.saveLine}</button>}
        </div>
        {error && <CartEditMessage error={error} packageChanged={Boolean(line.package)} lineErrorId={errorId} />}
        {line.components.length > 0 && <details className="cart-package">
          <summary>{t.packageContents}<ChevronDown size={16} aria-hidden="true" /></summary>
          <ul className="cart-package-parts">
            {line.components.map((component) => {
              const name = (component.names && localText(component.names, locale)) || component.model
              const item = preview.find(({ model }) => model === component.model)
              const checked = !excluded.includes(component.model)
              return <li key={component.model}>
                <div className="rental-component-main">
                  <div className="cart-thumb" aria-hidden="true"><EquipmentPhoto key={component.card_image?.url} photo={component.card_image ?? null} /></div>
                  <span className="cart-package-part-name">
                    <bdi>{name}</bdi> <bdi>× {number.format(component.quantity)}</bdi>
                    <small className="muted">{component.essential ? d.essential : d.optional}</small>
                  </span>
                  {!component.essential && <label className="rental-checkbox"><input type="checkbox" aria-label={t.include(name)} checked={checked} disabled={locked}
                    onChange={(event) => setExcluded(event.target.checked
                      ? excluded.filter((slug) => slug !== component.model) : [...excluded, component.model].sort())} /></label>}
                </div>
                {!checked ? <p className="muted">{t.excluded}</p> : item && pricing && <LinePricing item={item} pricing={pricing} />}
              </li>
            })}
          </ul>
        </details>}
      </form>
    </div>
  </li>
}

export default function CartPage() {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const a = accountCopy[locale]
  const booking = bookingCopy[locale]
  const { state } = useLocation()
  const { status } = useSession()
  const read = useCart()
  const edit = useCartEdit()
  const heading = useRef<HTMLHeadingElement>(null)
  const dateToggle = useRef<HTMLButtonElement>(null)
  const [editingDates, setEditingDates] = useState(false)
  const [editedLineId, setEditedLineId] = useState<string>()
  const [clearReview, setClearReview] = useState<ReturnType<typeof cartRevision>>()
  const [cleared, setCleared] = useState(false)
  const cart = read.data
  const pendingQuote = cart?.pending_quote
  const completedBooking = cart?.completed_booking_id
  const dates = cartDates(cart)
  const preview = cart?.preview
  const pricing = !read.isError && preview && 'items' in preview ? preview : undefined
  const previewProblem = !read.isError && preview && 'code' in preview ? preview.code : undefined
  const complete = pricing?.items.every((item) => item.rent_minor !== undefined && item.deposit_minor !== undefined)
  const locked = read.busy || read.isError
  const quoteReady = !locked && !read.isFetching && Boolean(complete && pricing?.items.length
    && pricing.items.every((item) => item.availability === 'available') && !cart?.merge_count)
  const number = new Intl.NumberFormat(locale)
  const lineError = edit.error && cart?.lines.some(({ id }) => id === editedLineId) ? edit.error : undefined

  function changeDates(dates: DateRange | { start_date: null; end_date: null }) {
    if (!cart || locked) return
    setEditedLineId(undefined)
    edit.mutate({ ...cartRevision(cart), ...dates }, {
      onSuccess: (updated) => {
        if (updated.preview && 'code' in updated.preview) return
        setEditingDates(false)
        dateToggle.current?.focus()
      },
    })
  }

  function clearCart() {
    if (!clearReview || !cart || locked) return
    setClearReview(undefined)
    setEditedLineId(undefined)
    edit.mutate({ ...clearReview, lines: [], start_date: null, end_date: null }, {
      onSuccess: () => {
        setCleared(true)
        setEditingDates(false)
        heading.current?.focus()
      },
    })
  }

  return <div className="wrap inner-page rental-page cart-page">
    <PageMeta title={g.cart} noIndex />
    <div className="breadcrumbs"><Link to="/">{g.home}</Link><Forward /><span>{g.cart}</span></div>
    <header className="cart-heading">
      <h1 ref={heading} tabIndex={-1}>{g.cart}</h1>
      {cart && cart.lines.length > 0 && <div className="cart-heading-actions">
        <Link className="text-link" to={`/equipment${queryString(dates)}`}>{t.continueBrowsing}<Forward /></Link>
        <button type="button" className="button button-secondary cart-clear-all" disabled={locked}
          onClick={() => { setClearReview(cartRevision(cart)); setCleared(false) }}><Trash2 size={17} aria-hidden="true" />{booking.clearCart}</button>
      </div>}
    </header>
    <div className="cart-feedback feedback-stack">
      {state?.copiedBooking && <StatusMessage tone="success">{state.copiedBooking === 'models' ? booking.flattened : booking.copied}</StatusMessage>}
      {cleared && cart?.lines.length === 0 && <StatusMessage tone="success">{booking.cleared}</StatusMessage>}
      {edit.error && !lineError && <CartEditMessage error={edit.error} />}
      <p role="status">{read.busy || (read.isFetching && cart) ? t.checking
        : edit.isSuccess && !cleared && previewProblem !== 'invalid_rental_dates' ? t.updated : ''}</p>
    </div>
    {clearReview && <ConfirmationDialog title={booking.clearCart} description={booking.clearCartIntro}
      confirm={booking.clearCart} dismiss={booking.keepCart} disabled={locked || !cart}
      onConfirm={clearCart} onDismiss={() => setClearReview(undefined)} />}
    {(pendingQuote || completedBooking) && status === 'active' && <section className="rental-surface cart-pending-quote" aria-labelledby="cart-pending-title">
      <span className="cart-period-icon"><ClipboardCheck size={21} aria-hidden="true" /></span>
      <div><h2 id="cart-pending-title">{pendingQuote ? booking.pendingTitle : booking.completedCart}</h2>
        <p className="muted">{pendingQuote ? booking.pendingIntro : booking.completedCartIntro}</p></div>
      <Link to={pendingQuote ? `/checkout/${pendingQuote.quote_id}` : `/account/bookings/${completedBooking}`}
        className="button button-primary">{pendingQuote ? booking.resumeQuote : booking.bookingDetails}<Forward /></Link>
    </section>}
    {!read.online ? <FetchState error={new Error(a.failed)} />
      : status === 'unavailable' ? <FetchState error={new Error(a.failed)} retry={() => { void restoreSession() }} />
      : read.isPending && <FetchState />}
    {cart && status === 'active' && <CartMergeReview cart={cart} locked={locked} />}
    {cart && status === 'guest' && cart.lines.length > 0 && <section className="cart-signin rental-surface">
      <div><h2>{a.cartGuestTitle}</h2><p className="muted">{a.cartGuestIntro}</p></div>
      <div className="rental-actions">
        <Link className="button button-primary" to="/login?next=cart">{a.login}</Link>
        <Link className="button button-secondary" to="/register?next=cart">{a.register}</Link>
      </div>
    </section>}
    {read.online && read.isError && <FetchState error={read.error} retry={() => { void read.refetch() }} />}
    {cart && (cart.lines.length > 0 || dates.start_date || editingDates) &&
      <section className="cart-period" aria-labelledby="cart-dates">
        <div className="cart-period-head">
          <span className="cart-period-icon"><CalendarDays size={21} aria-hidden="true" /></span>
          <div className="cart-period-caption">
            <h2 id="cart-dates">{t.rentalDates}</h2>
            {dates.start_date && dates.end_date
              ? <p><DateSpan start={dates.start_date} end={dates.end_date} /></p>
              : <p className="muted">{t.periodNeeded}</p>}
          </div>
          <button type="button" ref={dateToggle} className={`button ${dates.start_date ? 'button-secondary' : 'button-primary'}`}
            aria-expanded={editingDates} aria-controls="cart-date-editor" disabled={locked} onClick={() => setEditingDates(!editingDates)}>
            {editingDates ? t.closeDates : dates.start_date ? t.editDates : t.chooseDates}
          </button>
        </div>
        <div id="cart-date-editor" className="cart-date-editor" hidden={!editingDates}>
          <p className="muted">{t.allSameDates}</p>
          <DateForm compact dates={dates} showDuration submitLabel={t.saveDates} onSubmit={changeDates} pending={read.busy} disabled={locked} />
          {dates.start_date && <button type="button" className="button button-secondary cart-clear-dates" disabled={locked}
            onClick={() => changeDates({ start_date: null, end_date: null })}>{t.clearDates}</button>}
        </div>
        {previewProblem === 'invalid_rental_dates' && <p role="status" className="cart-period-error field-error">{t.invalidPeriod}</p>}
      </section>
    }
    {cart && cart.lines.length === 0 && !cart.merge_count && <section className="rental-surface rental-empty">
      <span className="cart-period-icon"><ShoppingCart size={23} aria-hidden="true" /></span>
      <h2>{t.cartEmptyTitle}</h2>
      <p className="muted">{t.empty}</p>
      <div className="rental-actions">
        <Link className="button button-primary" to={`/equipment${queryString(dates)}`}>{g.browse}</Link>
        <Link className="button button-secondary" to={`/packages${queryString(dates)}`}><PackageOpen size={18} aria-hidden="true" />{t.packages}</Link>
        <AssistantLink dates={dates} />
      </div>
    </section>}
    {cart && cart.lines.length > 0 && <>
      <div className="rental-body cart-layout">
        <section className="cart-items" aria-labelledby="cart-items-heading">
          <div className="cart-items-title">
            <h2 id="cart-items-heading">{t.cartItems}</h2>
            <span className="cart-count"><bdi aria-hidden="true">{number.format(cart.lines.length)}</bdi>
              <span className="sr-only">{t.lineCount(number.format(cart.lines.length))}</span>
            </span>
          </div>
          <ul className="cart-lines">
            {cart.lines.map((line) => <CartLineEditor key={JSON.stringify([line.id, line.quantity, line.excluded_optional])}
              line={line} pricing={pricing} locked={locked} dates={dates} error={editedLineId === line.id ? lineError : undefined}
              onRemove={() => {
                setEditedLineId(line.id)
                edit.mutate({ ...cartRevision(cart), lines: retainedLines(cart.lines.filter(({ id }) => id !== line.id)) }, {
                  onSuccess: () => heading.current?.focus(),
                })
              }}
              onSave={(quantity, excluded_optional) => {
                setEditedLineId(line.id)
                edit.mutate({ ...cartRevision(cart), lines:
                  retainedLines(cart.lines).map((entry) => entry.id === line.id ? { ...entry, quantity, excluded_optional } : entry),
                }, { onSuccess: () => heading.current?.focus() })
              }} />)}
          </ul>
        </section>
        <aside className="rental-surface cart-summary" aria-labelledby="cart-summary">
          <header className="cart-summary-head">
            <h2 id="cart-summary">{t.summary}</h2>
            <button type="button" className="icon-button" aria-label={t.refresh} title={t.refresh}
              onClick={() => { void read.refetch() }} disabled={locked || read.isFetching}>
              <RefreshCw size={18} aria-hidden="true" />
            </button>
          </header>
          {pricing ? <>
            <dl className="rental-totals">
              <div><dt>{t.days}</dt><dd><bdi>{number.format(pricing.days)}</bdi></dd></div>
              {complete && <>
                <div className="cart-rent-total"><dt>{t.rentalTotal}</dt><dd><UnitAmount amount={formatMinorMoney(pricing.rent_minor, pricing.currency, pricing.currency_exponent, locale)} /></dd></div>
                <div><dt>{t.depositTotal}</dt><dd><UnitAmount amount={formatMinorMoney(pricing.deposit_minor, pricing.currency, pricing.currency_exponent, locale)} /></dd></div>
              </>}
            </dl>
            {!complete && <p className="muted">{t.incompleteTotals}</p>}
            <p className="cart-checked muted">{t.checkedAt} <bdi>{new Intl.DateTimeFormat(locale, {
              dateStyle: 'short', timeStyle: 'short', timeZone: pricing.timezone,
            }).format(new Date(pricing.checked_at))}</bdi></p>
          </> : previewProblem && previewProblem !== 'invalid_rental_dates'
            ? <p role="status" className="field-error">{t.calendarUnavailable}</p>
            : <p className="muted">{t.noTotals}</p>}
          <p className="cart-summary-note muted">{t.notReserved}</p>
          {status === 'active' && !pendingQuote && !completedBooking && <div className="cart-checkout-entry">
            {quoteReady ? <Link className="button button-primary" to="/cart/checkout">{booking.createQuote}<Forward /></Link>
              : <><button type="button" className="button button-primary" disabled>{booking.createQuote}</button>
                <p className="muted">{booking.checkCart}</p></>}
          </div>}
          <AssistantLink dates={dates} />
        </aside>
      </div>
    </>}
  </div>
}
