import { useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { CalendarDays, X } from 'lucide-react'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { CatalogError, dateParams, formatMoney, isPrototype, localText, queryString, useLastCheckedPrices, useRead } from '../catalog/api'
import type { DateRange, EquipmentDetail, Price } from '../catalog/api'
import { DateForm, EquipmentPhoto, FetchState, Forward } from '../catalog/ui'
import { discoveryCopy } from '../discovery/copy'
import { comparisonLimit, useComparison } from '../discovery/selection'
import { AssistantLink } from '../rental/links'
import PageMeta from '../PageMeta'

function validSlugs(slugs: string[]) {
  return slugs.length <= comparisonLimit && new Set(slugs).size === slugs.length
    && slugs.every((slug) => /^[A-Za-z0-9_-]{1,80}$/.test(slug))
}

function PriceCell({ price, field }: { price: Price; field: 'daily_minor' | 'deposit_minor' }) {
  const { locale } = usePreferences()
  const amount = formatMoney(price, field, locale)
  return amount ? <bdi className="amount" dir="ltr">{amount}</bdi> : <span>{copy[locale].priceOnRequest}</span>
}

type ComparableSpec = EquipmentDetail['specifications'][number]
const specKey = (spec: ComparableSpec, item: EquipmentDetail) => `${item.sector}/${item.category}:${spec.definition.key}`

function SpecCell({ spec }: { spec?: ComparableSpec }) {
  const t = discoveryCopy[usePreferences().locale]
  if (!spec) return <><span aria-hidden="true">—</span><span className="sr-only">{t.missingSpec}</span></>
  const { value, definition } = spec
  if (typeof value === 'boolean') return value ? t.yes : t.no
  return <bdi>{value}{definition.unit ? ` ${definition.unit}` : ''}</bdi>
}

function ComparisonTable({ items, dates, catalogSearch, checkedItems, availability, remove }: {
  items: EquipmentDetail[]
  dates: Partial<DateRange>
  catalogSearch: string
  checkedItems?: EquipmentDetail[]
  availability?: EquipmentDetail[]
  remove: (slug: string) => void
}) {
  const { locale } = usePreferences()
  const t = copy[locale]
  const d = discoveryCopy[locale]
  const statuses = isPrototype ? t.sampleAvailability : t.availability
  const specifications = new Map(items.flatMap((item) =>
    item.specifications.map((spec) => [specKey(spec, item), spec.definition.labels] as const)))
  const prices = new Map(checkedItems?.map(({ slug, price }) => [slug, price] as const))

  return (
    <div className="comparison-scroll" role="region" tabIndex={0} aria-label={d.compare}>
      <table className="comparison-table">
        <caption className="sr-only">{d.compare}</caption>
        <thead><tr>
          <th scope="col">{d.comparisonField}</th>
          {items.map((item) => {
            const name = localText(item.names, locale)
            return <th scope="col" key={item.slug}>
              <button type="button" className="comparison-remove" aria-label={`${d.remove} ${name}`}
                onClick={() => remove(item.slug)}><X size={17} aria-hidden="true" /></button>
              <Link to={`/equipment/${item.slug}${queryString(dates)}`} state={{ catalogSearch }} className="comparison-product">
                {item.card_image && <div className="comparison-photo">
                  <EquipmentPhoto key={item.card_image.url} photo={item.card_image} />
                </div>}
                <bdi>{name}</bdi>
                <bdi className="muted">{item.sku}</bdi>
              </Link>
            </th>
          })}
        </tr></thead>
        <tbody>
          <tr><th scope="row">{t.dailyRate}</th>
            {items.map((item) => <td key={item.slug}><PriceCell price={prices.get(item.slug) ?? item.price} field="daily_minor" /></td>)}
          </tr>
          <tr><th scope="row">{t.deposit}</th>
            {items.map((item) => <td key={item.slug}><PriceCell price={prices.get(item.slug) ?? item.price} field="deposit_minor" /></td>)}
          </tr>
          {availability && <tr><th scope="row">{d.comparisonAvailability}</th>
            {items.map((item) => {
              const checked = availability.find(({ slug }) => slug === item.slug)
              const status = checked?.availability ?? 'not_checked'
              return <td key={item.slug}>
                <span className={`availability availability-${status}`}>{statuses[status]}</span>
              </td>
            })}
          </tr>}
          {Array.from(specifications, ([key, label]) =>
            <tr key={key}><th scope="row"><bdi>{localText(label, locale)}</bdi></th>
              {items.map((item) => <td key={item.slug}>
                <SpecCell spec={item.specifications.find((entry) => specKey(entry, item) === key)} />
              </td>)}
            </tr>,
          )}
        </tbody>
      </table>
    </div>
  )
}

export default function Compare() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const d = discoveryCopy[locale]
  const { items, setItems } = useComparison()
  const heading = useRef<HTMLHeadingElement>(null)
  const [params, setParams] = useSearchParams()
  const state = useLocation().state as { catalogSearch?: string } | null
  const catalog = new URLSearchParams(state?.catalogSearch)
  const dates = dateParams(params)
  const raw = params.get('models')
  const slugs = raw === null ? items.map(({ slug }) => slug) : raw.split(',').map((slug) => slug.trim())
  const valid = validSlugs(slugs)
  const models = slugs.join(',')
  const runnable = valid && slugs.length > 1
  const dateKey = queryString(dates)
  const [draft, setDraft] = useState({ dateKey, dirty: false })
  if (draft.dateKey !== dateKey) setDraft({ dateKey, dirty: false })
  const dirty = draft.dateKey === dateKey && draft.dirty
  const base = useRead<EquipmentDetail[]>(`catalog/compare/${queryString({ models })}`, runnable)
  const dated = useRead<EquipmentDetail[]>(
    `catalog/compare/${queryString({ models, ...dates })}`, runnable && Boolean(dates.start_date) && Boolean(base.data),
  )
  const checkedItems = useLastCheckedPrices(`${locale}:${models}`, dates.start_date && !dated.isPlaceholderData ? dated.data : undefined)
  const missingItem = base.error instanceof CatalogError && base.error.status === 404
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
  const catalogSearch = catalog.toString()
  const catalogLink = { pathname: '/equipment', search: catalogSearch }

  function choose(next: string[]) {
    const visibleItems = base.data ?? items
    const comparison = next.map((slug) => visibleItems.find((item) => item.slug === slug)).filter((item) => item !== undefined)
    setItems(comparison.map(({ slug, names }) => ({ slug, names })))
    const search = new URLSearchParams(params)
    if (next.length) search.set('models', next.join(','))
    else search.delete('models')
    setParams(search, { state })
    heading.current?.focus()
  }

  function updateDates(range?: DateRange) {
    setDraft({ dateKey, dirty: false })
    if (range && queryString(range) === dateKey) {
      void dated.refetch()
      return
    }
    setParams(queryString({ models, ...range }), { state })
  }

  return (
    <div className="wrap inner-page discovery-page">
      <PageMeta title={d.compare} description={d.compareIntro} noIndex />
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward />
        <Link to={catalogLink}>{t.catalog}</Link><Forward /><span>{d.compare}</span>
      </div>
      <header className="discovery-intro">
        <h1 ref={heading} tabIndex={-1}>{d.compare}</h1>
        <p>{d.compareIntro}</p>
        <AssistantLink dates={dates} />
      </header>
      {!runnable ? (
        <FetchState>
          <p>{valid ? d.chooseMore : d.compareInvalid}</p>
          <Link className="button button-primary" to={catalogLink}>{t.browse}<Forward /></Link>
          {slugs.length > 0 && <button className="button button-secondary" type="button" onClick={() => choose([])}>
            {d.clearComparison}
          </button>}
        </FetchState>
      ) : base.isError ? (
        <FetchState error={base.error} retry={missingItem ? undefined : () => { void base.refetch() }}>
          {missingItem ? <>
            <p>{d.compareMissing}</p>
            <button className="button button-secondary" type="button" onClick={() => choose([])}>{d.clearComparison}</button>
          </> : undefined}
        </FetchState>
      ) : base.data ? <>
        <section className="comparison-dates" aria-labelledby="comparison-dates-heading">
          <h2 id="comparison-dates-heading"><CalendarDays size={19} aria-hidden="true" />{d.compareDates}</h2>
          <div className="comparison-date-controls">
            <DateForm dates={dates} compact onSubmit={updateDates} onDirtyChange={(dirty) => setDraft({ dateKey, dirty })}
              submitLabel={t.check} pending={!dirty && dated.isFetching} />
            {dates.start_date && <button className="button button-secondary" type="button" onClick={() => updateDates()}>
              {t.removeDates}
            </button>}
          </div>
          <p className="muted">{isPrototype ? t.previewNote : t.checkNote}</p>
        </section>
        {!dirty && dated.isError && <FetchState error={dated.error} retry={() => { void dated.refetch() }} />}
        <ComparisonTable items={base.data} dates={dates} catalogSearch={catalogSearch} checkedItems={checkedItems}
          availability={dates.start_date && !dirty && !dated.isFetching && !dated.isError ? dated.data : undefined}
          remove={(slug) => choose(slugs.filter((entry) => entry !== slug))} />
      </> : <FetchState />}
    </div>
  )
}
