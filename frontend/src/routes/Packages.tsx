import { lazy, Suspense, useState } from 'react'
import { Layers3, PackageOpen } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { CatalogError, dateParams, isPrototype, localText, queryString, useRead } from '../catalog/api'
import type { Page } from '../catalog/api'
import { FetchState, Forward } from '../catalog/ui'
import { copy } from '../copy'
import { discoveryCopy } from '../discovery/copy'
import { usePreferences } from '../preferences'
import PageMeta from '../PageMeta'
import type { EquipmentPackage } from '../rental/api'
import '../discovery/discovery.css'

const PackageBuilder = lazy(() => import('../rental/PackageBuilder'))

export default function Packages() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const d = discoveryCopy[locale]
  const [params] = useSearchParams()
  const requested = params.get('page')
  const page = requested && /^[1-9]\d{0,8}$/.test(requested) ? Number(requested) : 1
  const packages = useRead<Page<EquipmentPackage>>(`catalog/packages/${queryString({ page: page > 1 ? String(page) : undefined })}`)
  const number = new Intl.NumberFormat(locale)
  const dates = dateParams(params)
  const search = queryString({ ...dates, page: page > 1 ? String(page) : undefined })
  const missingPage = packages.error instanceof CatalogError && packages.error.status === 404

  return (
    <div className="wrap inner-page discovery-page">
      <PageMeta title={d.packages} description={d.packagesIntro} />
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward /><span>{d.packages}</span></div>
      <header className="discovery-intro">
        <h1>{d.packages}</h1>
        <p>{d.packagesIntro}</p>
      </header>
      {packages.isPending && <FetchState />}
      {packages.isError && <FetchState error={packages.error} retry={missingPage ? undefined : () => { void packages.refetch() }}>
        {missingPage ? <>
          <p>{d.packagePageMissing}</p>
          <Link className="button button-secondary" to={`/packages${queryString(dates)}`}>{d.packages}</Link>
        </> : undefined}
      </FetchState>}
      {packages.data?.count === 0 && <FetchState>{d.packagesEmpty}</FetchState>}
      {packages.data && packages.data.results.length > 0 && (
        <div className="package-grid">
          {packages.data.results.map(({ slug, current_version: version }) => (
            <article key={slug}>
              <Link className="package-card" to={`/packages/${slug}${search}`}>
                <span className="package-icon"><Layers3 size={23} aria-hidden="true" /></span>
                <h2><bdi>{localText(version.labels, locale)}</bdi></h2>
                <p className="package-description" dir="auto">{localText(version.description, locale)}</p>
                {version.components.length > 0 && <ul className="package-tags" aria-label={d.components}>
                  {version.components.slice(0, 3).map((item) =>
                    <li key={item.model}><bdi>{item.names ? localText(item.names, locale) : item.model}</bdi></li>,
                  )}
                  {version.components.length > 3 && <li>{d.moreComponents(number.format(version.components.length - 3))}</li>}
                </ul>}
                <span className="package-cta">{d.packageDetails}<Forward /></span>
              </Link>
            </article>
          ))}
        </div>
      )}
      {packages.data && (packages.data.previous || packages.data.next) && (
        <nav className="pagination" aria-label={d.listingsPages}>
          {packages.data.previous && <Link className="button button-secondary"
            to={{ search: queryString({ ...dates, page: page > 2 ? String(page - 1) : undefined }) }}>{t.previous}</Link>}
          {packages.data.next && <Link className="button button-secondary"
            to={{ search: queryString({ ...dates, page: String(page + 1) }) }}>{t.next}</Link>}
        </nav>
      )}
    </div>
  )
}

function PackageDetails({ slug }: { slug: string }) {
  const { locale } = usePreferences()
  const t = copy[locale]
  const d = discoveryCopy[locale]
  const [open, setOpen] = useState(false)
  const [params] = useSearchParams()
  const dates = dateParams(params)
  const result = useRead<EquipmentPackage>(`catalog/packages/${encodeURIComponent(slug)}/`)
  const version = result.data?.current_version
  const missing = result.error instanceof CatalogError && result.error.status === 404
  const name = version && localText(version.labels, locale)
  const description = version && localText(version.description, locale)
  const number = new Intl.NumberFormat(locale)

  return (
    <div className="wrap inner-page discovery-page">
      <PageMeta title={name ?? (missing ? d.packageMissing : d.packages)}
        description={description?.slice(0, 155) || d.packagesIntro} noIndex={!version} />
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward />
        <Link to={{ pathname: '/packages', search: params.toString() }}>{d.packages}</Link>
        {name && <><Forward /><span dir="auto">{name}</span></>}
      </div>
      {result.isPending && <FetchState />}
      {result.isError && <FetchState error={result.error} retry={missing ? undefined : () => { void result.refetch() }}>
        {missing ? <div className="discovery-intro"><h1>{d.packageMissing}</h1><p>{d.packageMissingText}</p></div> : undefined}
      </FetchState>}
      {version && <>
        <header className="discovery-intro package-heading">
          <span className="package-icon"><PackageOpen size={24} aria-hidden="true" /></span>
          <h1><bdi>{name}</bdi></h1>
          {description && <p dir="auto">{description}</p>}
        </header>
        {!isPrototype && <p><button className="button button-primary" type="button" aria-expanded={open}
          aria-controls="package-builder" onClick={() => setOpen(!open)}>{t.customizePackage}</button></p>}
        <div id="package-builder">
          {open && <Suspense fallback={<FetchState />}><PackageBuilder key={version.version} slug={slug} version={version} dates={dates} /></Suspense>}
        </div>
        {!open && <section className="package-components" aria-labelledby="package-components-title">
          <h2 id="package-components-title">{d.components}</h2>
          <p className="muted">{d.packagePrices}</p>
          <ul>
            {version.components.map((item) => (
              <li key={item.model}>
                <Link to={`/equipment/${item.model}${queryString(dates)}`} className="package-component-link">
                  <span><bdi>{item.names ? localText(item.names, locale) : item.model}</bdi><Forward /></span>
                  <span className={`package-kind${item.essential ? ' package-kind-essential' : ''}`}>
                    {item.essential ? d.essential : d.optional}
                  </span>
                  <span className="package-quantity">{t.quantity} <bdi className="amount">{number.format(item.quantity)}</bdi></span>
                </Link>
              </li>
            ))}
          </ul>
        </section>}
      </>}
    </div>
  )
}

export function PackageDetail() {
  const { slug = '' } = useParams()
  return <PackageDetails key={slug} slug={slug} />
}
