import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { PackageOpen, RefreshCw, ShoppingCart } from 'lucide-react'
import { Link } from 'react-router-dom'
import { localText, queryString } from '../catalog/api'
import type { DateRange } from '../catalog/api'
import { DateForm, FetchState, Forward } from '../catalog/ui'
import { copy } from '../copy'
import PageMeta from '../PageMeta'
import { discoveryCopy } from '../discovery/copy'
import { usePreferences } from '../preferences'
import { cartDates, cartRevision, formatMinorMoney, retainedLines, useCart, useCartEdit } from './api'
import type { CartLine, CartPricing } from './api'
import { rentalCopy } from './copy'
import { AssistantLink } from './links'
import { CartEditMessage, UnitAmount } from './selection'
import './rental.css'

function LinePricing({ item, pricing }: { item: CartPricing['items'][number]; pricing: CartPricing }) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const number = new Intl.NumberFormat(locale)
  const daily = formatMinorMoney(item.daily_minor, pricing.currency, pricing.currency_exponent, locale)
  return <div className="line-pricing">
    <p className={`availability availability-${item.availability}`}>{g.availability[item.availability]}</p>
    <p>{g.dailyRate} <UnitAmount amount={daily} /></p>
    {item.availability === 'unavailable' && item.verified_model_quantity !== null
      && item.verified_model_quantity < item.requested_model_quantity
      && <p className="muted">{t.unitsVerified(number.format(item.verified_model_quantity))}</p>}
  </div>
}

function CartLineEditor({ line, pricing, locked, dates, onSave, onRemove }: {
  line: CartLine; pricing?: CartPricing; locked: boolean; dates: Partial<DateRange>
  onSave: (quantity: number, excludedOptional?: string[]) => void; onRemove: () => void
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const number = new Intl.NumberFormat(locale)
  const [quantity, setQuantity] = useState(String(line.quantity))
  const [excluded, setExcluded] = useState(line.excluded_optional)
  const d = discoveryCopy[locale]
  const label = (line.labels && localText(line.labels, locale)) || line.model || line.package
  const changed = Number(quantity) !== line.quantity || JSON.stringify(excluded) !== JSON.stringify(line.excluded_optional)
  const preview = pricing?.items.filter((item) => item.cart_line === line.id) ?? []
  const detailPath = line.package ? `/packages/${line.package}` : `/equipment/${line.model}`

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (changed && !locked) onSave(Number(quantity), line.package ? excluded : undefined)
  }

  return <li className="cart-line rental-surface">
    <div className="cart-line-title">
      <h3><Link to={`${detailPath}${queryString(dates)}`}><bdi>{label}</bdi></Link></h3>
      <button type="button" className="button button-secondary rental-remove" aria-label={`${t.remove} ${label}`}
        disabled={locked} onClick={onRemove}>{t.remove}</button>
    </div>
    {line.model && pricing && preview[0] && <LinePricing item={preview[0]} pricing={pricing} />}
    <form onSubmit={save} className="cart-line-edit">
      {line.components.length > 0 && <ul className="rental-components">
        {line.components.map((component) => {
          const name = (component.names && localText(component.names, locale)) || component.model
          const item = preview.find(({ model }) => model === component.model)
          const checked = !excluded.includes(component.model)
          return <li key={component.model}>
            <div className="rental-component-main">
              {!component.essential && <label className="rental-checkbox"><input type="checkbox" aria-label={t.include(name)} checked={checked} disabled={locked}
                onChange={(event) => setExcluded(event.target.checked
                  ? excluded.filter((slug) => slug !== component.model) : [...excluded, component.model].sort())} /></label>}
              <span><bdi>{name}</bdi> <bdi>× {number.format(component.quantity)}</bdi></span>
              <span className={`package-kind${component.essential ? ' package-kind-essential' : ''}`}>
                {component.essential ? d.essential : d.optional}
              </span>
            </div>
            {!checked ? <p className="muted">{t.excluded}</p> : item && pricing && <LinePricing item={item} pricing={pricing} />}
          </li>
        })}
      </ul>}
      <div className="cart-line-actions">
        <label className="date-field cart-quantity"><span>{g.quantity}</span>
          <input aria-label={`${g.quantity} ${label}`} type="number" min="1" max="2147483647" step="1" required
            disabled={locked} value={quantity} onChange={(event) => setQuantity(event.target.value)} />
        </label>
        <button className="button button-secondary" type="submit" disabled={locked || !changed}>{t.saveLine}</button>
      </div>
    </form>
  </li>
}

export default function CartPage() {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const read = useCart()
  const edit = useCartEdit()
  const heading = useRef<HTMLHeadingElement>(null)
  const cart = read.data
  const dates = cartDates(cart)
  const preview = cart?.preview
  const pricing = !read.isError && preview && 'items' in preview ? preview : undefined
  const complete = pricing?.items.every((item) => item.rent_minor !== undefined && item.deposit_minor !== undefined)
  const number = new Intl.NumberFormat(locale)
  const locked = read.busy || read.isError

  function changeDates(dates: DateRange | { start_date: null; end_date: null }) {
    if (cart && !locked) edit.mutate({ ...cartRevision(cart), ...dates })
  }

  return <div className="wrap inner-page rental-page cart-page">
    <PageMeta title={g.cart} noIndex />
    <div className="breadcrumbs"><Link to="/">{g.home}</Link><Forward /><span>{g.cart}</span></div>
    <header className="discovery-intro">
      <span className="package-icon"><ShoppingCart size={23} aria-hidden="true" /></span>
      <h1 ref={heading} tabIndex={-1}>{g.cart}</h1><p>{t.cartIntro}</p>
    </header>
    {read.isPending && <FetchState />}
    {read.isError && <FetchState error={read.error} retry={() => { void read.refetch() }} />}
    {cart && cart.lines.length === 0 && <section className="rental-surface rental-empty">
      <p>{t.empty}</p>
      <div className="rental-actions">
        <Link className="button button-primary" to={`/equipment${queryString(dates)}`}>{g.browse}</Link>
        <Link className="button button-secondary" to={`/packages${queryString(dates)}`}><PackageOpen size={18} aria-hidden="true" />{t.packages}</Link>
        <AssistantLink dates={dates} />
      </div>
    </section>}
    {cart && cart.lines.length > 0 && <div className="rental-body">
      <div className="rental-stack">
        <section className="rental-surface" aria-labelledby="cart-dates">
          <h2 id="cart-dates">{t.rentalDates}</h2><p className="muted">{t.allSameDates}</p>
          <DateForm compact dates={dates} submitLabel={t.saveDates} onSubmit={changeDates} pending={read.busy} disabled={locked} />
          <div className="rental-actions">
            {dates.start_date && <button type="button" className="button button-secondary" disabled={locked}
              onClick={() => changeDates({ start_date: null, end_date: null })}>{t.clearDates}</button>}
            <Link className="text-link" to={`/equipment${queryString(dates)}`}>{g.browse}</Link>
            <AssistantLink dates={dates} />
          </div>
        </section>
        <section aria-labelledby="cart-items">
          <h2 id="cart-items">{t.cartItems}</h2>
          <ul className="cart-lines">
            {cart.lines.map((line) => <CartLineEditor key={JSON.stringify([line.id, line.quantity, line.excluded_optional])}
              line={line} pricing={pricing} locked={locked} dates={dates}
              onRemove={() => {
                edit.mutate({ ...cartRevision(cart), lines: retainedLines(cart.lines.filter(({ id }) => id !== line.id)) }, {
                  onSuccess: () => heading.current?.focus(),
                })
              }}
              onSave={(quantity, excluded_optional) => edit.mutate({ ...cartRevision(cart), lines:
                retainedLines(cart.lines).map((entry) => entry.id === line.id ? { ...entry, quantity, excluded_optional } : entry),
              }, { onSuccess: () => heading.current?.focus() })} />)}
          </ul>
        </section>
      </div>
      <aside className="rental-surface cart-summary" aria-labelledby="cart-summary">
        <h2 id="cart-summary">{t.summary}</h2>
        {pricing ? <>
          <p className="muted">{t.checkedAt} <bdi>{new Intl.DateTimeFormat(locale, {
            dateStyle: 'short', timeStyle: 'short', timeZone: pricing.timezone,
          }).format(new Date(pricing.checked_at))}</bdi></p>
          <dl className="rental-totals">
            <div><dt>{t.days}</dt><dd><bdi>{number.format(pricing.days)}</bdi></dd></div>
            {complete && <>
              <div><dt>{t.rentalTotal}</dt><dd><UnitAmount amount={formatMinorMoney(pricing.rent_minor, pricing.currency, pricing.currency_exponent, locale)} /></dd></div>
              <div><dt>{t.depositTotal}</dt><dd><UnitAmount amount={formatMinorMoney(pricing.deposit_minor, pricing.currency, pricing.currency_exponent, locale)} /></dd></div>
            </>}
          </dl>
          {!complete && <p className="muted">{t.incompleteTotals}</p>}
        </> : !read.isError && preview && 'code' in preview ? <p role="status" className="field-error">
          {preview.code === 'invalid_rental_dates' ? t.invalidPeriod : t.calendarUnavailable}
        </p> : <p className="muted">{t.noTotals}</p>}
        <p className="muted">{t.notReserved}</p>
        <button type="button" className="button button-secondary" onClick={() => { void read.refetch() }} disabled={locked || read.isFetching}>
          <RefreshCw size={17} aria-hidden="true" />{t.refresh}
        </button>
      </aside>
    </div>}
    <div className="cart-feedback">
      {edit.error && <CartEditMessage error={edit.error} />}
      <p role="status">{read.busy || (read.isFetching && cart) ? t.checking : edit.isSuccess ? t.updated : ''}</p>
    </div>
  </div>
}
