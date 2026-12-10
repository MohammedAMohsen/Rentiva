import { Link, useSearchParams } from 'react-router-dom'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import PageMeta from '../PageMeta'
import { localText, queryString, useCategories, useSectors } from '../catalog/api'
import { FetchState, Forward } from '../catalog/ui'

export default function Directory() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const [params, setParams] = useSearchParams()
  const sector = params.get('sector') ?? ''
  const page = params.get('page') ?? '1'
  const sectors = useSectors()
  const categories = useCategories(sector, page)

  return (
    <div className="wrap inner-page">
      <PageMeta title={t.categoryDirectory} description={t.categoryHelp} noIndex={Boolean(sector || params.has('page'))} />
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward /><span>{t.categoryDirectory}</span></div>
      <h1>{t.categoryDirectory}</h1>
      <p className="directory-intro muted">{t.categoryHelp}</p>
      <div className="directory-layout">
        <aside className="catalog-facets">
          <h2>{t.sectors}</h2>
          <div className="sector-filters">
            <Link className="chip" to="/categories" aria-current={!sector ? 'page' : undefined}>{t.allSectors}</Link>
            {sectors.data?.map((entry) => (
              <Link className="chip" key={entry.slug} to={`/categories${queryString({ sector: entry.slug })}`}
                aria-current={sector === entry.slug ? 'page' : undefined}><bdi>{localText(entry.labels, locale)}</bdi></Link>
            ))}
          </div>
          {sectors.isError && <FetchState error={sectors.error} retry={() => { void sectors.refetch() }} />}
        </aside>
        <section aria-label={t.categoryDirectory}>
          {!categories.data && <FetchState error={categories.error} retry={() => { void categories.refetch() }} />}
          {categories.data?.count === 0 && <FetchState>{t.catalogEmptyCategories}</FetchState>}
          <div className="directory-grid">
            {categories.data?.results.map((entry) => {
              const parent = categories.data.results.find((category) => category.id === entry.parent)
              const sectorSlug = sectors.data?.find((option) => option.id === entry.sector)?.slug
              if (!sectorSlug) return null
              return (
                <Link className="directory-card" key={entry.id} to={`/equipment${queryString({ sector: sectorSlug, category: entry.slug })}`}>
                  <span>{parent && <small>{localText(parent.labels, locale)}</small>}<strong dir="auto">{localText(entry.labels, locale)}</strong></span>
                  <Forward />
                </Link>
              )
            })}
          </div>
          <div className="pagination">
            {categories.data?.previous && <button className="button button-secondary" onClick={() => setParams({ sector, page: String(Number(page) - 1) })}>{t.previous}</button>}
            {categories.data?.next && <button className="button button-secondary" onClick={() => setParams({ sector, page: String(Number(page) + 1) })}>{t.next}</button>}
          </div>
        </section>
      </div>
    </div>
  )
}
