import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { CalendarDays, CircleCheck, Clock3, Info, ShieldCheck } from 'lucide-react'
import { NotFound } from '../App'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { CatalogError, dateParams, formatMoney, isPrototype, localText, queryString, useEquipment, useSectors } from '../catalog/api'
import type { DateRange, EquipmentDetail } from '../catalog/api'
import { DateForm, EquipmentPhoto, FetchState, Forward } from '../catalog/ui'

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
  const [params, setParams] = useSearchParams()
  const dates = dateParams(params)
  const rawQuantity = params.get('quantity') ?? '1'
  const quantity = /^\d{1,5}$/.test(rawQuantity) && Number(rawQuantity) >= 1 && Number(rawQuantity) <= 10000 ? Number(rawQuantity) : 1
  const search = queryString({ ...dates, quantity: dates.start_date ? String(quantity) : undefined })
  const base = useEquipment(slug, '')
  const [draft, setDraft] = useState({ search, dirty: false })
  if (draft.search !== search) setDraft({ search, dirty: false })
  const dirty = draft.search === search && draft.dirty
  const dated = useEquipment(slug, search)
  const sectors = useSectors()
  const item = base.data ?? dated.data
  if (!item && base.error instanceof CatalogError && base.error.status === 404) return <NotFound />
  if (!item) return <div className="wrap inner-page"><FetchState error={base.error} retry={() => { void base.refetch() }} /></div>

  const name = localText(item.names, locale)
  const sector = sectors.data?.results.find((entry) => entry.slug === item.sector)
  const daily = formatMoney(item.price, 'daily_minor', locale)
  const deposit = formatMoney(item.price, 'deposit_minor', locale)
  const description = localText(item.description, locale)
  const guide = localText(item.guide, locale)
  const availability = dirty ? 'not_checked' : (search ? dated.data : item)?.availability
  const Icon = availability === 'available' ? CircleCheck : availability === 'not_checked' ? Clock3 : Info
  const verified = dated.data?.verified_quantity
  const texts = isPrototype ? t.sampleAvailability : t.availability
  const days = dates.start_date && dates.end_date
    ? (Date.parse(dates.end_date) - Date.parse(dates.start_date)) / 86_400_000 + 1
    : 0

  function check(range: DateRange, units = 1) {
    setDraft({ search, dirty: false })
    const next = { ...range, quantity: String(units) }
    if (queryString(next) === search) void dated.refetch()
    else setParams(next)
  }

  return (
    <div className="wrap inner-page">
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward /><Link to={`/equipment${queryString(dates)}`}>{t.catalog}</Link><Forward /><span><bdi>{name}</bdi></span></div>
      <div className="detail-grid">
        <div className="detail-heading">
          {sector && <Link className="eyebrow" to={`/equipment${queryString({ ...dates, sector: sector.slug })}`}>{localText(sector.labels, locale)}</Link>}
          <h1><bdi>{name}</bdi></h1>
          <p className="model-name"><bdi>{item.sku}</bdi></p>
        </div>
        <div className="detail-gallery"><Gallery item={item} /></div>
        <section className="rental-panel" aria-labelledby="detail-dates-heading">
          <div className="detail-price">{daily ? <><bdi className="amount" dir="ltr">{daily}</bdi> <span className="muted">{t.day}</span></> : t.priceOnRequest}</div>
          {deposit && <div className="deposit">
            <ShieldCheck size={21} aria-hidden="true" /><div><div className="deposit-title"><strong>{t.deposit}</strong><bdi className="amount" dir="ltr">{deposit}</bdi></div><p>{t.depositText}</p></div>
          </div>}
          <h2 id="detail-dates-heading"><CalendarDays size={21} aria-hidden="true" />{t.when}</h2>
          <DateForm dates={dates} quantity={quantity} onSubmit={check} submitLabel={t.check} compact pending={!dirty && dated.isFetching}
            onDirtyChange={(dirty) => setDraft({ search, dirty })} />
          <div className="rental-status" aria-live="polite" aria-atomic="true">
            {!dirty && dated.isFetching ? <p>{t.loading}</p> : !dirty && dated.isError ? (
              <p className="field-error">{dated.error instanceof CatalogError && dated.error.status === 400 ? t.dateLimit : t.loadError}</p>
            ) : availability && (
              <p className={`availability availability-${availability}`}><Icon size={18} aria-hidden="true" />{texts[availability]}</p>
            )}
            {!dirty && days > 0 && <p className="detail-help">{t.incl(days)}</p>}
            {availability === 'unavailable' && typeof verified === 'number' && <p className="detail-help">{t.enough(verified)}</p>}
          </div>
          <p className="detail-help">{isPrototype ? t.previewNote : t.checkNote}</p>
        </section>
        <section className="detail-information" aria-label={t.description}>
          {description && <><h2>{t.description}</h2><p className="plain-copy" dir="auto">{description}</p></>}
          {item.specifications.length > 0 && <>
            <h2>{t.specs}</h2>
            <dl className="specs">{item.specifications.map(({ definition, value }) => (
              <div key={definition.key}><dt dir="auto">{localText(definition.labels, locale)}</dt><dd><bdi>{String(value)} {definition.unit}</bdi></dd></div>
            ))}</dl>
          </>}
          {item.accessories.length > 0 && <>
            <h2>{t.accessories}</h2><ul>
              {item.accessories.map((accessory) => <li key={`${accessory.model}:${accessory.relation}`}>
                <Link to={`/equipment/${accessory.model}${queryString(dates)}`}><bdi>{localText(accessory.names, locale)}</bdi></Link> × {accessory.quantity}
              </li>)}
            </ul>
          </>}
          {guide && <><h2>{t.guide}</h2><p className="plain-copy" dir="auto">{guide}</p></>}
        </section>
      </div>
    </div>
  )
}

export default function Detail() {
  const { slug = '' } = useParams()
  return <Details key={slug} slug={slug} />
}
