import { useState } from 'react'
import { Search } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { dateParams, localText, useCatalog, useSectors } from '../catalog/api'
import type { Filters } from '../catalog/api'
import { DateForm, EquipmentCard, FetchState, Forward } from '../catalog/ui'

export default function Catalog() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const [params, setParams] = useSearchParams()
  const dates = dateParams(params)
  const dateKey = JSON.stringify(dates)
  const [draft, setDraft] = useState({ dateKey, dirty: false })
  if (draft.dateKey !== dateKey) setDraft({ dateKey, dirty: false })
  const filters: Filters = {
    ...dates,
    q: params.get('q') ?? undefined,
    sector: params.get('sector') ?? undefined,
    ordering: params.get('ordering') ?? undefined,
    page: params.get('page') ?? undefined,
  }
  const items = useCatalog(filters)
  const showAvailability = !items.isFetching && !(draft.dateKey === dateKey && draft.dirty)
  const sectors = useSectors()
  const filtered = Boolean(filters.sector || filters.q || filters.start_date)
  const currentSector = sectors.data?.results.find((sector) => sector.slug === filters.sector)
  const page = Number(filters.page ?? 1)

  function update(next: Partial<Filters>) {
    const result = new URLSearchParams(params)
    result.delete('page')
    for (const [key, value] of Object.entries(next)) {
      if (value) result.set(key, value)
      else result.delete(key)
    }
    setParams(result)
  }

  return (
    <div className="wrap inner-page">
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward /><span>{t.catalog}</span></div>
      <section className="catalog-intro">
        <div><h1>{currentSector ? localText(currentSector.labels, locale) : t.allEquipment}</h1><p>{t.rentalDays}</p></div>
        <DateForm dates={dates} compact onDirtyChange={(dirty) => setDraft({ dateKey, dirty })} onSubmit={(next) => {
          setDraft({ dateKey, dirty: false })
          if (next.start_date === dates.start_date && next.end_date === dates.end_date && !filters.page) void items.refetch()
          else update(next)
        }} submitLabel={t.check} />
      </section>
      <div className="catalog-filters">
        <form key={filters.q ?? ''} className="search-form" role="search" onSubmit={(event) => {
          event.preventDefault()
          const input = new FormData(event.currentTarget).get('q')
          update({ q: typeof input === 'string' ? input.trim() : '' })
        }}>
          <Search size={20} aria-hidden="true" />
          <input type="search" name="q" aria-label={t.search} defaultValue={filters.q}
            placeholder={t.searchPlaceholder} maxLength={150} dir="auto" />
          <button type="submit" className="button button-secondary">{t.searchButton}</button>
        </form>
        <label className="sort-field">{t.order}
          <select value={filters.ordering ?? 'relevance'} onChange={(e) => update({ ordering: e.target.value })}>
            <option value="relevance">{t.relevant}</option>
            <option value="price">{t.ascending}</option>
            <option value="-price">{t.descending}</option>
          </select>
        </label>
      </div>
      {sectors.isError && <FetchState error={sectors.error} retry={() => { void sectors.refetch() }} />}
      {sectors.data && sectors.data.count > 0 && (
        <div className="sector-filters" role="group" aria-label={t.sectors}>
          <button className="chip" type="button" aria-pressed={!filters.sector} onClick={() => update({ sector: '' })}>{t.allSectors}</button>
          {sectors.data.results.map((sector) => <button type="button" className="chip" key={sector.slug}
            aria-pressed={filters.sector === sector.slug} onClick={() => update({ sector: sector.slug })}>
            <bdi>{localText(sector.labels, locale)}</bdi>
          </button>)}
        </div>
      )}
      {items.isPending && <FetchState />}
      {items.isError && <FetchState error={items.error} retry={() => { void items.refetch() }} />}
      {items.data?.count === 0 && <FetchState>
        {filtered ? t.noResults : t.empty}
        {filtered && <Link className="button button-secondary" to="/equipment">{t.reset}</Link>}
      </FetchState>}
      {items.data && items.data.results.length > 0 && (
        <>
          <p className="results-count" role="status">{t.results(items.data.count)}</p>
          <div className="equipment-grid">
            {items.data.results.map((item, index) => <EquipmentCard item={item} key={item.slug} dates={dates}
              eager={index < 4} showAvailability={showAvailability} sector={sectors.data?.results.find((entry) => entry.slug === item.sector)} />)}
          </div>
          {(items.data.previous || items.data.next) && <div className="pagination">
            {items.data.previous && <button className="button button-secondary" onClick={() => update({ page: String(page - 1) })}>{t.previous}</button>}
            {items.data.next && <button className="button button-secondary" onClick={() => update({ page: String(page + 1) })}>{t.next}<Forward /></button>}
          </div>}
        </>
      )}
    </div>
  )
}
