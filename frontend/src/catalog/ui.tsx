import { useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { ArrowRight, CalendarDays, Camera, Drill, ImageOff, MapPin, PackageSearch, Speaker, Tent } from 'lucide-react'
import { Link } from 'react-router-dom'
import { copy } from '../copy'
import LoadingState from '../LoadingState'
import { usePreferences } from '../preferences'
import { CatalogError, formatMoney, isPrototype, localText, photoSource, queryString } from './api'
import type { DateRange, Equipment, EquipmentImage, Sector } from './api'

export function Forward() {
  return <ArrowRight className="forward" size={19} aria-hidden="true" />
}

export function HowToRent() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const steps = [
    { Icon: PackageSearch, title: t.stepOne, text: t.stepOneText },
    { Icon: CalendarDays, title: t.stepTwo, text: t.stepTwoText },
    { Icon: MapPin, title: t.stepThree, text: t.stepThreeText },
  ]
  return (
    <section id="how-it-works" className="how section-space" aria-labelledby="how-heading">
      <div>
        <h2 id="how-heading">{t.how}</h2>
        <p>{t.howText}</p>
      </div>
      <ol className="steps">
        {steps.map(({ Icon, title, text }) => (
          <li key={title}>
            <Icon aria-hidden="true" />
            <h3>{title}</h3>
            <p>{text}</p>
          </li>
        ))}
      </ol>
    </section>
  )
}

const sectorIcons = { photo: Camera, tools: Drill, events: Speaker, outdoors: Tent }

export function SectorTile({ sector }: { sector: Sector }) {
  const { locale } = usePreferences()
  const Icon = Object.hasOwn(sectorIcons, sector.slug) ? sectorIcons[sector.slug as keyof typeof sectorIcons] : PackageSearch
  return (
    <Link to={`/equipment${queryString({ sector: sector.slug })}`} className="sector-tile">
      <div className={`sector-picture sector-${sector.slug}`}>
        {isPrototype && sector.photo
          ? <img src={sector.photo} loading="lazy" width="512" height="512" alt="" />
          : <Icon size={52} strokeWidth={1.4} aria-hidden="true" />}
      </div>
      <span className="sector-name"><bdi>{localText(sector.labels, locale)}</bdi><span className="sector-arrow"><Forward /></span></span>
    </Link>
  )
}

export function EquipmentPhoto({ photo, description = '', eager = false }: {
  photo: EquipmentImage | null; description?: string; eager?: boolean
}) {
  const { locale } = usePreferences()
  const [failed, setFailed] = useState(false)
  const url = photoSource(photo?.url)
  if (!url || failed) {
    return <div className="missing-photo"><ImageOff size={30} strokeWidth={1.4} aria-hidden="true" /><span>{copy[locale].photoMissing}</span></div>
  }
  return <img src={url} alt={description} width="512" height="512" loading={eager ? 'eager' : 'lazy'} onError={() => setFailed(true)} />
}

export function EquipmentCard({ item, sector, dates, eager, catalogSearch, showAvailability = true, actions }: {
  item: Equipment; sector?: Sector; dates?: Partial<DateRange>; eager?: boolean; catalogSearch?: string; showAvailability?: boolean
  actions?: ReactNode
}) {
  const { locale } = usePreferences()
  const t = copy[locale]
  const price = formatMoney(item.price, 'daily_minor', locale)
  const availability = isPrototype ? t.sampleAvailability : t.availability
  return (
    <article className="equipment-card">
      <Link className="equipment-link" to={`/equipment/${item.slug}${queryString(dates ?? {})}`} state={catalogSearch === undefined ? undefined : { catalogSearch }}>
        <div className="equipment-image"><EquipmentPhoto key={item.card_image?.url} photo={item.card_image} eager={eager} /></div>
        <div className="equipment-copy">
          {sector && <span className="equipment-sector" dir="auto">{localText(sector.labels, locale)}</span>}
          <h3><bdi>{localText(item.names, locale)}</bdi></h3>
          <span className="model-name"><bdi>{item.sku}</bdi></span>
          {showAvailability && item.availability !== 'not_checked' && <p className={`availability availability-${item.availability}`}>{availability[item.availability]}</p>}
          <div className="equipment-price">
            <span>{price ? <><bdi className="amount" dir="ltr">{price}</bdi> <span className="muted">{t.day}</span></> : t.priceOnRequest}</span>
            <span className="sector-arrow"><Forward /></span>
          </div>
        </div>
      </Link>
      {actions}
    </article>
  )
}

export function DateSpan({ start, end }: { start: string; end: string }) {
  const { locale } = usePreferences()
  const display = new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeZone: 'UTC' })
  return <bdi>{display.formatRange(new Date(start), new Date(end))}</bdi>
}

export function FetchState({ error, retry, children }: { error?: Error | null; retry?: () => void; children?: ReactNode }) {
  const { locale } = usePreferences()
  const t = copy[locale]
  if (!error && children == null) return <LoadingState />
  return (
    <div className="fetch-state" role={error ? 'alert' : 'status'}>
      {children ?? (error instanceof CatalogError && error.status === 400 ? t.invalidSearch : t.loadError)}
      {error && retry && <button type="button" className="button button-secondary" onClick={retry}>{t.retry}</button>}
    </div>
  )
}

export function DateForm({ dates, quantity, onSubmit, submitLabel, secondarySubmit, compact, pending, disabled, onDirtyChange, showDuration, children }: {
  dates: Partial<DateRange>
  quantity?: number
  onSubmit: (dates: DateRange, quantity?: number) => void
  submitLabel: string
  secondarySubmit?: boolean
  compact?: boolean
  pending?: boolean
  disabled?: boolean
  onDirtyChange?: (dirty: boolean) => void
  showDuration?: boolean
  children?: ReactNode
}) {
  const { locale } = usePreferences()
  const t = copy[locale]
  const submitted = { start: dates.start_date ?? '', end: dates.end_date ?? '', units: String(quantity ?? 1) }
  const revision = JSON.stringify(submitted)
  const [draft, setDraft] = useState({ revision, ...submitted })
  if (draft.revision !== revision) setDraft({ revision, ...submitted })
  const { start, end, units } = draft
  const invalidOrder = Boolean(start && end && end < start)
  const days = start && end && !invalidOrder ? (Date.parse(end) - Date.parse(start)) / 86_400_000 + 1 : 0

  function edit(field: 'start' | 'end' | 'units', value: string) {
    const next = { ...draft, [field]: value }
    setDraft(next)
    onDirtyChange?.(next.start !== submitted.start || next.end !== submitted.end || next.units !== submitted.units)
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!start || !end || invalidOrder) return
    onSubmit({ start_date: start, end_date: end }, quantity !== undefined ? Number(units) : undefined)
  }

  return (
    <form className={compact ? 'date-form date-form-compact' : 'date-form'} onSubmit={submit}>
      <label className="date-field field-shell">
        <span>{t.pickup}</span>
        <input type="date" required disabled={disabled} value={start} onChange={(e) => edit('start', e.target.value)} />
      </label>
      <label className="date-field field-shell">
        <span>{t.returnDate}</span>
        <input type="date" required disabled={disabled} value={end} min={start || undefined} onChange={(e) => edit('end', e.target.value)} aria-invalid={invalidOrder || undefined} />
      </label>
      {quantity !== undefined && (
        <label className="date-field field-shell quantity-field">
          <span>{t.quantity}</span>
          <input type="number" min="1" max="10000" step="1" required disabled={disabled} value={units} onChange={(e) => edit('units', e.target.value)} />
        </label>
      )}
      {children}
      {showDuration && <p className="date-form-duration muted" role="status">{days > 0 ? t.incl(days) : ''}</p>}
      <button className={`button ${secondarySubmit ? 'button-secondary' : 'button-primary'} date-submit`}
        disabled={disabled || pending} type="submit">{pending ? t.loading : submitLabel}<Forward /></button>
      {invalidOrder && <span className="field-error" role="alert">{t.orderDates}</span>}
    </form>
  )
}
