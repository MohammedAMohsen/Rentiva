import { useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { BookOpen, CalendarDays, ChevronDown, CircleCheck, Clock3, Info, ShieldCheck } from 'lucide-react'
import { NotFound } from '../App'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { CatalogError, dateParams, formatMoney, isPrototype, localText, queryString, useEquipment, useLastCheckedPrices, useSectors } from '../catalog/api'
import type { DateRange, EquipmentDetail } from '../catalog/api'
import { DateForm, EquipmentPhoto, FetchState, Forward } from '../catalog/ui'
import PageMeta from '../PageMeta'
import { CompareToggle } from '../discovery/selection'
import { formatMinorMoney } from '../rental/api'
import { rentalCopy } from '../rental/copy'
import { AssistantLink } from '../rental/links'
import { AddToCart, UnitAmount } from '../rental/selection'
import '../rental/rental.css'

function Gallery({ item }: { item: EquipmentDetail }) {
  const { locale } = usePreferences()
  const [selected, setSelected] = useState(0)
  const image = item.images[selected] ?? item.card_image
  const name = localText(item.names, locale)
  const t = copy[locale]
  return <div>
    <div className="detail-image">
      <EquipmentPhoto key={image?.url} photo={image} description={image ? localText(image.labels, locale) || name : ''} eager />
    </div>
    {item.images.length > 1 && <div className="thumbnails">
      {item.images.map((photo, index) => <button className="thumbnail" key={photo.position} aria-pressed={index === selected}
        aria-label={`${t.photoView} ${index + 1}`} onClick={() => setSelected(index)}>
        <EquipmentPhoto photo={photo} />
      </button>)}
    </div>}
  </div>
}

function Details({ slug }: { slug: string }) {
  const { locale } = usePreferences()
  const t = copy[locale]
  const r = rentalCopy[locale]
  const [params, setParams] = useSearchParams()
  const dates = dateParams(params)
  const state = useLocation().state as { catalogSearch?: string } | null
  const catalog = new URLSearchParams(state?.catalogSearch)
  if (catalog.get('start_date') !== (dates.start_date ?? null) || catalog.get('end_date') !== (dates.end_date ?? null)) {
    catalog.delete('page')
    catalog.delete('start_date')
    catalog.delete('end_date')
    if (dates.start_date && dates.end_date) {
      catalog.set('start_date', dates.start_date)
      catalog.set('end_date', dates.end_date)
    }
  }
  if (!dates.start_date) catalog.delete('available_only')
  const rawQuantity = params.get('quantity') ?? '1'
  const quantity = /^\d{1,5}$/.test(rawQuantity) && Number(rawQuantity) >= 1 && Number(rawQuantity) <= 10000 ? Number(rawQuantity) : 1
  const search = queryString({ ...dates, quantity: dates.start_date ? String(quantity) : undefined })
  const base = useEquipment(slug, '')
  const [draft, setDraft] = useState({ search, dirty: false })
  if (draft.search !== search) setDraft({ search, dirty: false })
  const dirty = draft.search === search && draft.dirty
  const dated = useEquipment(slug, search)
  const checkedPrice = useLastCheckedPrices(locale, search && !dated.isPlaceholderData ? dated.data?.price : undefined)
  const sectors = useSectors()
  const item = base.data ?? dated.data
  if (!item && base.error instanceof CatalogError && base.error.status === 404) return <NotFound />
  if (!item) return <div className="wrap inner-page"><FetchState error={base.error} retry={() => { void base.refetch() }} /></div>

  const name = localText(item.names, locale)
  const sector = sectors.data?.find((entry) => entry.slug === item.sector)
  const price = checkedPrice ?? item.price
  const daily = formatMoney(price, 'daily_minor', locale)
  const deposit = formatMoney(price, 'deposit_minor', locale)
  const description = localText(item.description, locale)
  const guide = localText(item.guide, locale).trim()
  const hasInformation = Boolean(description || guide || item.specifications.length || item.accessories.length)
  const availability = dirty ? 'not_checked' : (search ? dated.data : item)?.availability
  const Icon = availability === 'available' ? CircleCheck : availability === 'not_checked' ? Clock3 : Info
  const verified = dated.data?.verified_quantity
  const texts = isPrototype ? t.sampleAvailability : t.availability
  const range = dates.start_date && dates.end_date ? { start_date: dates.start_date, end_date: dates.end_date } : undefined
  const days = range
    ? (Date.parse(range.end_date) - Date.parse(range.start_date)) / 86_400_000 + 1
    : 0
  const verifiedPrice = range && !dirty && !dated.isFetching && !dated.isError && !dated.isPlaceholderData ? dated.data?.price : undefined
  const ready = verifiedPrice && availability === 'available' && range
  const number = new Intl.NumberFormat(locale)
  function estimatedAmount(field: 'daily_minor' | 'deposit_minor', multiplier: number) {
    const raw = verifiedPrice?.[field]
    if (!verifiedPrice || !raw || !/^\d+$/.test(raw)) return null
    return formatMinorMoney(String(BigInt(raw) * BigInt(multiplier)), verifiedPrice.currency, verifiedPrice.currency_exponent, locale)
  }

  function check(range: DateRange, units = 1) {
    setDraft({ search, dirty: false })
    const next = { ...range, quantity: String(units) }
    if (queryString(next) === search) void dated.refetch()
    else setParams(next, { state })
  }

  return (
    <div className="wrap inner-page equipment-detail">
      <PageMeta title={name} description={description.slice(0, 180)} noIndex={Boolean(params.size)} />
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward /><Link to={{ pathname: "/equipment", search: catalog.toString() }}>{t.catalog}</Link><Forward /><span><bdi>{name}</bdi></span></div>
      <div className="detail-grid">
        <div className="detail-heading">
          {sector && <Link className="eyebrow" to={`/equipment${queryString({ ...dates, sector: sector.slug })}`}>{localText(sector.labels, locale)}</Link>}
          <h1><bdi>{name}</bdi></h1>
          <p className="model-name"><bdi>{item.sku}</bdi></p>
        </div>
        <div className="detail-gallery"><Gallery item={item} /></div>
        <div className="detail-rental">
          <section className="rental-panel" aria-labelledby="detail-dates-heading">
            <div className="detail-price"><span className="rate-label">{t.dailyRate}</span>{daily ? <bdi className="amount" dir="ltr">{daily}</bdi> : <span>{t.priceOnRequest}</span>}</div>
            {deposit && <div className="deposit">
              <ShieldCheck size={21} aria-hidden="true" /><div><div className="deposit-title"><strong>{t.deposit}</strong><bdi className="amount" dir="ltr">{deposit}</bdi></div><p>{t.depositText}</p></div>
            </div>}
            <div className="detail-availability">
              <h2 id="detail-dates-heading"><CalendarDays size={21} aria-hidden="true" />{t.when}</h2>
              <DateForm dates={dates} quantity={quantity} onSubmit={check} submitLabel={t.check} compact pending={!dirty && dated.isFetching}
                onDirtyChange={(dirty) => setDraft({ search, dirty })} />
              <div className="rental-status" aria-live="polite" aria-atomic="true">
                {!dirty && dated.isFetching ? <p>{t.loading}</p> : !dirty && dated.isError ? (
                  <p className="field-error">{dated.error instanceof CatalogError && dated.error.status === 400 ? t.dateLimit : t.loadError}</p>
                ) : availability && (
                  <p className={`availability availability-${availability}`}><Icon size={18} aria-hidden="true" />{texts[availability]}</p>
                )}
                {!dirty && days > 0 && (isPrototype || !verifiedPrice) && <p className="detail-help">{t.incl(days)}</p>}
                {availability === 'unavailable' && typeof verified === 'number' && <p className="detail-help">{t.enough(verified)}</p>}
              </div>
              <p className="detail-help">{isPrototype ? t.previewNote : t.checkNote}</p>
            </div>
            {!isPrototype && <div className="detail-estimate">
              {verifiedPrice && days > 0 && <dl className="rental-totals">
                <div><dt>{r.days}</dt><dd><bdi>{number.format(days)}</bdi></dd></div>
                <div><dt>{t.quantity}</dt><dd><bdi>{number.format(quantity)}</bdi></dd></div>
                <div><dt>{r.rentalTotal}</dt><dd><UnitAmount amount={estimatedAmount('daily_minor', days * quantity)} /></dd></div>
                <div><dt>{r.depositTotal}</dt><dd><UnitAmount amount={estimatedAmount('deposit_minor', quantity)} /></dd></div>
              </dl>}
              {ready ? <AddToCart key={search} lines={[{ model: item.slug, quantity }]} dates={range} label={r.add} />
                : !verifiedPrice && <p className="detail-help">{r.checkFirst}</p>}
            </div>}
          </section>
          <div className="detail-compare"><CompareToggle item={item} placement="detail" />
            <AssistantLink dates={dates} query={item.sku} sector={item.sector} />
          </div>
        </div>
        {hasInformation && <section className="detail-information" aria-labelledby="detail-information-heading">
          <h2 id="detail-information-heading">{t.description}</h2>
          {description && <p className="plain-copy" dir="auto">{description}</p>}
          {guide && <details className="disclosure disclosure-motion detail-guide">
            <summary><BookOpen size={19} aria-hidden="true" /><span>{t.guide}</span><ChevronDown size={18} aria-hidden="true" /></summary>
            <div className="disclosure-content"><p className="plain-copy" dir="auto">{guide}</p></div>
          </details>}
          {item.specifications.length > 0 && <>
            <h3>{t.specs}</h3>
            <dl className="specs">{item.specifications.map(({ definition, value }) => (
              <div key={definition.key}>
                <dt dir="auto">{localText(definition.labels, locale)} <bdi className="muted"><code>{definition.key}</code></bdi></dt>
                <dd><bdi>{String(value)} {definition.unit}</bdi></dd>
              </div>
            ))}</dl>
          </>}
          {item.accessories.length > 0 && <>
            <h3>{t.accessories}</h3><ul>
              {item.accessories.map((accessory) => <li key={`${accessory.model}:${accessory.relation}`}>
                <Link to={`/equipment/${accessory.model}${queryString(dates)}`}><bdi>{localText(accessory.names, locale)}</bdi></Link> × {accessory.quantity}
              </li>)}
            </ul>
          </>}
        </section>}
      </div>
    </div>
  )
}

export default function Detail() {
  const { slug = '' } = useParams()
  return <Details key={slug} slug={slug} />
}
