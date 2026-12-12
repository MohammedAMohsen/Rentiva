import { useLayoutEffect, useRef, useState } from 'react'
import { CalendarDays, Check, ChevronRight, SlidersHorizontal, X } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { copy } from '../copy'
import { AssistantLink } from '../rental/links'
import { usePreferences } from '../preferences'
import { CatalogError, dateParams, localText, useCatalog, useCategoryOptions, useFacet, useSectors, useSpecifications } from '../catalog/api'
import type { Facet, Filters } from '../catalog/api'
import { DateForm, EquipmentCard, FetchState, Forward } from '../catalog/ui'
import PageMeta from '../PageMeta'
import { CompareToggle } from '../discovery/selection'
import { PriceBounds, SpecificationFilter } from '../catalog/advanced'
import { useHeadquarters } from '../content/api'
import './catalog-filters.css'

function FilterSelect({ title, value, options, update, allLabel }: {
  title: string; value?: string; options: Facet[]; update: (value: string) => void; allLabel?: string
}) {
  const { locale } = usePreferences()
  return (
    <label className="catalog-select">
      {title}
      <select value={value ?? ''} onChange={(event) => update(event.target.value)}>
        <option value="">{allLabel ?? copy[locale].allOptions}</option>
        {value && !options.some((entry) => entry.slug === value) && <option value={value}>{value}</option>}
        {options.map((entry) => <option key={entry.slug} value={entry.slug}>{localText(entry.labels, locale)}</option>)}
      </select>
    </label>
  )
}

export default function Catalog() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const [params, setParams] = useSearchParams()
  const dates = dateParams(params)
  const [panel, setPanel] = useState<'filters' | 'dates' | null>(null)
  const [draftAvailableOnly, setDraftAvailableOnly] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    if (panel && dialog.current && !dialog.current.open) dialog.current.showModal()
  }, [panel])
  const availableOnly = Boolean(dates.start_date && params.get('available_only') === 'true')
  const filters: Filters = {
    ...dates,
    q: params.get('q') ?? undefined,
    sector: params.get('sector') ?? undefined,
    category: params.get('category') ?? undefined,
    brand: params.get('brand') ?? undefined,
    tag: params.get('tag') ?? undefined,
    price_min: params.get('price_min') ?? undefined,
    price_max: params.get('price_max') ?? undefined,
    spec_key: params.get('spec_key') ?? undefined,
    spec_value: params.get('spec_value') ?? undefined,
    available_only: availableOnly ? 'true' : undefined,
    ordering: params.get('ordering') ?? undefined,
    page: params.get('page') ?? undefined,
  }
  const items = useCatalog(filters)
  const errorCode = items.error instanceof CatalogError ? items.error.code : undefined
  const availabilityError = errorCode === 'availability_search_too_broad' ? t.availabilityRefine
    : errorCode === 'availability_verification_unavailable' ? t.availabilityCheckIncomplete : null
  const results = items.isError && availableOnly ? undefined : items.data
  const showAvailability = !items.isFetching && !items.isError
  const sectors = useSectors()
  const categories = useCategoryOptions(filters.sector)
  const showFilters = panel === 'filters'
  const brands = useFacet('brands', showFilters || Boolean(filters.brand))
  const tags = useFacet('tags', showFilters || Boolean(filters.tag))
  const headquarters = useHeadquarters(showFilters)
  const filtered = [...params.keys()].some((key) => key !== 'page' && key !== 'ordering')
  const currentSector = sectors.data?.find((sector) => sector.slug === filters.sector)
  const currentCategory = categories.data?.find((category) => category.slug === filters.category)
  const specification = useSpecifications(currentCategory, showFilters)
  const specOptions = specification.data?.filter((option) => option.category === currentCategory?.id) ?? []
  const currency = headquarters.data?.currency
  const title = filters.q ? t.searchResults
    : currentCategory ? localText(currentCategory.labels, locale)
    : currentSector ? localText(currentSector.labels, locale) : t.allEquipment
  const page = Number(filters.page ?? 1)
  const hasMoreFilters = Boolean(filters.category || filters.brand || filters.tag || filters.price_min || filters.price_max || filters.spec_key)

  function update(next: Partial<Filters>) {
    const result = new URLSearchParams(params)
    result.delete('page')
    if (!dates.start_date) result.delete('available_only')
    for (const [key, value] of Object.entries(next)) {
      if (value) result.set(key, value)
      else result.delete(key)
    }
    setParams(result)
  }

  function selectSector(sector: string) {
    update({ sector, category: '', spec_key: '', spec_value: '' })
  }

  function selectCategory(category: string) {
    update({ category, spec_key: '', spec_value: '' })
  }

  return (
    <div className="wrap inner-page">
      <PageMeta title={title} noIndex={items.isError || [...params.keys()].some((key) => !['sector', 'category'].includes(key))} />
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward /><span>{t.catalog}</span></div>
      <section className="catalog-intro" aria-labelledby="catalog-heading">
        <h1 id="catalog-heading">{title}</h1>
        {filtered && <div className="active-filters" role="group" aria-label={t.activeFilters}>
          {filters.q && <button type="button" className="filter-tag" aria-label={`${t.clearSearch} «${filters.q}»`} onClick={() => update({ q: '' })}>
            <bdi>{filters.q}</bdi><X size={16} aria-hidden="true" />
          </button>}
          {filters.sector && <button type="button" className="filter-tag" aria-label={`${t.clearSector} «${currentSector ? localText(currentSector.labels, locale) : filters.sector}»`} onClick={() => selectSector('')}>
            <bdi>{currentSector ? localText(currentSector.labels, locale) : filters.sector}</bdi><X size={16} aria-hidden="true" />
          </button>}
          {([{ field: 'category', title: t.category, options: categories.data }, { field: 'brand', title: t.brand, options: brands.data }, { field: 'tag', title: t.tag, options: tags.data }] as const)
            .map(({ field, title: label, options }) => {
              const value = filters[field]
              const match = options?.find((entry) => entry.slug === value)
              return value && <button type="button" key={field} className="filter-tag" onClick={() => field === 'category' ? selectCategory('') : update({ [field]: '' })}>
                <span>{label} · <bdi>{match ? localText(match.labels, locale) : value}</bdi></span><X size={16} aria-hidden="true" />
              </button>
            })}
          {(filters.price_min || filters.price_max) && <button type="button" className="filter-tag" onClick={() => update({ price_min: '', price_max: '' })}>{t.priceRange}<X size={16} aria-hidden="true" /></button>}
          {filters.spec_key && <button type="button" className="filter-tag" onClick={() => update({ spec_key: '', spec_value: '' })}>
            {t.specs} · <bdi>{filters.spec_value}</bdi><X size={16} aria-hidden="true" />
          </button>}
          {dates.start_date && <button type="button" className="filter-tag" aria-label={`${t.removeDates} ${dates.start_date} – ${dates.end_date}`} onClick={() => update({ start_date: '', end_date: '', available_only: '' })}>
            <CalendarDays size={16} aria-hidden="true" /><bdi>{dates.start_date} – {dates.end_date}</bdi><X size={16} aria-hidden="true" />
          </button>}
          {availableOnly && <button type="button" className="filter-tag" aria-label={`${t.showAllAvailability} · ${t.availableOnly}`}
            onClick={() => update({ available_only: '' })}>{t.availableOnly}<X size={16} aria-hidden="true" /></button>}
        </div>}
      </section>
      <div className="catalog-layout">
        <aside className="catalog-filter-rail" aria-labelledby="filters-heading">
          <h2 id="filters-heading">{t.filters}</h2>
          {sectors.isError && <div className="catalog-sector-error"><FetchState error={sectors.error} retry={() => { void sectors.refetch() }} /></div>}
          {sectors.data && sectors.data.length > 0 && (
            <div className="catalog-sector-list" role="group" aria-label={t.sectors}>
              <button type="button" aria-pressed={!filters.sector} onClick={() => selectSector('')}>
                <span>{t.allSectors}</span>{!filters.sector && <Check size={17} aria-hidden="true" />}
              </button>
              {sectors.data.map((sector) => <button type="button" key={sector.slug} aria-pressed={filters.sector === sector.slug}
                onClick={() => { if (filters.sector !== sector.slug) selectSector(sector.slug) }}>
                <bdi>{localText(sector.labels, locale)}</bdi>
                {filters.sector === sector.slug && <Check size={17} aria-hidden="true" />}
              </button>)}
            </div>
          )}
          <div className="catalog-filter-actions">
            <button type="button" aria-haspopup="dialog" aria-controls="catalog-filter-dialog" data-filtered={hasMoreFilters || undefined} onClick={() => setPanel('filters')}>
              <SlidersHorizontal size={18} aria-hidden="true" />
              <span className="catalog-filter-label">{t.moreFilters}</span>
              <span className="catalog-filter-label-mobile">{t.filters}</span>
              <ChevronRight size={15} className="forward" aria-hidden="true" />
            </button>
            <button type="button" aria-haspopup="dialog" aria-controls="catalog-filter-dialog" data-filtered={Boolean(dates.start_date) || undefined} onClick={() => {
              setDraftAvailableOnly(availableOnly)
              setPanel('dates')
            }}>
              <CalendarDays size={18} aria-hidden="true" /><span>{t.rentalFilters}</span>
              <ChevronRight size={15} className="forward" aria-hidden="true" />
            </button>
          </div>
        </aside>
        <section className="catalog-results" aria-labelledby="catalog-heading">
          <div className="catalog-toolbar">
            <p className="results-count" role="status">{results ? t.results(results.count) : items.isPending ? t.loading : ''}</p>
            <label className="sort-field">{t.order}
              <select value={filters.ordering ?? 'relevance'} onChange={(e) => update({ ordering: e.target.value })}>
                <option value="relevance">{t.relevant}</option>
                <option value="price">{t.ascending}</option>
                <option value="-price">{t.descending}</option>
              </select>
            </label>
          </div>
          <AssistantLink dates={dates} query={filters.q} sector={filters.sector} />
          {items.isError && (availabilityError ? <FetchState error={items.error}>
            {availabilityError}
            <button type="button" className="button button-secondary" onClick={() => update({ available_only: '' })}>{t.showAllAvailability}</button>
          </FetchState> : <FetchState error={items.error} retry={() => { void items.refetch() }} />)}
          {results?.count === 0 && <FetchState>
            {availableOnly ? t.noAvailable : filtered ? t.noResults : t.empty}
            {availableOnly && <button type="button" className="button button-secondary" onClick={() => update({ available_only: '' })}>{t.showAllAvailability}</button>}
            {filtered && <Link className="button button-secondary" to="/equipment">{t.reset}</Link>}
          </FetchState>}
          {results && results.results.length > 0 && (
            <>
              <div className="equipment-grid">
                {results.results.map((item, index) => <EquipmentCard item={item} key={item.slug} dates={dates} catalogSearch={params.toString()}
                  eager={index < 3} showAvailability={showAvailability} sector={sectors.data?.find((entry) => entry.slug === item.sector)}
                  actions={<CompareToggle item={item} />} />)}
              </div>
              {(results.previous || results.next) && <div className="pagination">
                {results.previous && <button className="button button-secondary" onClick={() => update({ page: String(page - 1) })}>{t.previous}</button>}
                {results.next && <button className="button button-secondary" onClick={() => update({ page: String(page + 1) })}>{t.next}<Forward /></button>}
              </div>}
            </>
          )}
        </section>
      </div>
      <dialog id="catalog-filter-dialog" className="catalog-filter-dialog" ref={dialog} aria-labelledby="catalog-filter-title"
        onClose={() => setPanel(null)}>
        {panel && <>
          <div className="catalog-dialog-header">
            {showFilters ? <SlidersHorizontal size={22} aria-hidden="true" /> : <CalendarDays size={22} aria-hidden="true" />}
            <h2 id="catalog-filter-title">{showFilters ? t.filters : t.rentalFilters}</h2>
            <button type="button" className="catalog-dialog-close" aria-label={t.close} onClick={() => dialog.current?.close()}><X size={21} aria-hidden="true" /></button>
          </div>
          {showFilters ? <>
            <div className="catalog-dialog-body catalog-filter-fields">
              <div className="catalog-filter-pair">
                {sectors.isError && <FetchState error={sectors.error} retry={() => { void sectors.refetch() }} />}
                {sectors.data && <FilterSelect title={t.sectors} value={filters.sector} options={sectors.data} update={selectSector} allLabel={t.allSectors} />}
                {Boolean(categories.data?.length || filters.category) && <FilterSelect title={t.category} value={filters.category}
                  options={categories.data ?? []} update={selectCategory} />}
                {categories.isError && <FetchState error={categories.error} retry={() => { void categories.refetch() }} />}
                {Boolean(brands.data?.length || filters.brand) && <FilterSelect title={t.brand} value={filters.brand} options={brands.data ?? []} update={(brand) => update({ brand })} />}
                {Boolean(tags.data?.length || filters.tag) && <FilterSelect title={t.tag} value={filters.tag} options={tags.data ?? []} update={(tag) => update({ tag })} />}
                {brands.isError && <FetchState error={brands.error} retry={() => { void brands.refetch() }} />}
                {tags.isError && <FetchState error={tags.error} retry={() => { void tags.refetch() }} />}
                {(brands.isPending || tags.isPending || sectors.isPending || (filters.sector && categories.isPending)) && <FetchState />}
              </div>
              {headquarters.isError && <FetchState error={headquarters.error} retry={() => { void headquarters.refetch() }} />}
              {currency && <PriceBounds key={JSON.stringify([filters.price_min, filters.price_max, currency])} currency={currency} filters={filters} update={update} />}
              {specification.isError && <FetchState error={specification.error} retry={() => { void specification.refetch() }} />}
              {specOptions.length > 0 && <SpecificationFilter key={JSON.stringify([currentCategory?.id, filters.spec_key, filters.spec_value])}
                options={specOptions} filters={filters} update={update} />}
            </div>
            <div className="catalog-dialog-footer">
              <button type="button" className="button button-primary" onClick={() => dialog.current?.close()}>{t.viewResults}<Forward /></button>
            </div>
          </> : <div className="catalog-dialog-body catalog-date-panel">
            <p>{t.rentalDays}</p>
            <DateForm dates={dates} onSubmit={(next) => {
              if (next.start_date === dates.start_date && next.end_date === dates.end_date && draftAvailableOnly === availableOnly && !filters.page) void items.refetch()
              else update({ ...next, available_only: draftAvailableOnly ? 'true' : '' })
              dialog.current?.close()
            }} submitLabel={t.check}>
              <label className="availability-filter">
                <input type="checkbox" checked={draftAvailableOnly} onChange={(event) => setDraftAvailableOnly(event.target.checked)} />
                {t.availableOnly}
              </label>
            </DateForm>
          </div>}
        </>}
      </dialog>
    </div>
  )
}
