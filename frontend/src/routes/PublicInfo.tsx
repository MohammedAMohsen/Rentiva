import type { ReactNode } from 'react'
import { CalendarDays, ChevronDown, FileText } from 'lucide-react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { CatalogError, dateParams, localText, queryString, useRead } from '../catalog/api'
import type { Bilingual, Page } from '../catalog/api'
import { FetchState, Forward } from '../catalog/ui'
import { useHeadquarters } from '../content/api'
import { contentCopy } from '../content/copy'
import { publicDate, publicTime, publicTimeRange, weekday } from '../content/format'
import PageMeta from '../PageMeta'
import '../content.css'

type PublicPage = { slug: string; title: Bilingual; body: Bilingual; published_at: string }
type Guide = { names: Bilingual; guide: Bilingual }
type Policy = { policy: { terms: Bilingual; published_at: string } | null }
function PublicLayout({ title, description, noIndex = false, parent, children }: {
  title: string
  description?: string
  noIndex?: boolean
  parent?: { name: string; path: string }
  children: ReactNode
}) {
  const t = copy[usePreferences().locale]
  return (
    <div className="wrap inner-page public-info">
      <PageMeta title={title} description={description} noIndex={noIndex} />
      <div className="breadcrumbs">
        <Link to="/">{t.home}</Link><Forward />
        {parent && <><Link to={parent.path}>{parent.name}</Link><Forward /></>}
        <span dir="auto">{title}</span>
      </div>
      <h1 dir="auto">{title}</h1>
      {children}
    </div>
  )
}

function PublishedDate({ value }: { value: string }) {
  const { locale } = usePreferences()
  return <p className="info-published"><CalendarDays size={17} aria-hidden="true" />
    {contentCopy[locale].published}
    <time dateTime={value}><bdi>{publicDate(value, locale)}</bdi></time>
  </p>
}

export function ContentIndex() {
  const { locale } = usePreferences()
  const t = contentCopy[locale]
  const labels = copy[locale]
  const [params] = useSearchParams()
  const candidate = Number(params.get('page') ?? 1)
  const page = Number.isSafeInteger(candidate) && candidate > 0 ? candidate : 1
  const { data, error, isPending, refetch } = useRead<Page<PublicPage>>(`content/${page > 1 ? `?page=${page}` : ''}`)
  return (
    <PublicLayout title={t.info} description={t.infoIntro} noIndex={!data?.count}>
      <p className="info-intro">{t.infoIntro}</p>
      {isPending && <FetchState />}
      {error && <FetchState error={error} retry={error instanceof CatalogError && error.status === 404 ? undefined : () => void refetch()}>
        {error instanceof CatalogError && error.status === 404
          ? <><span>{t.missing}</span><Link className="button button-secondary" to="/info">{t.info}</Link></>
          : undefined}
      </FetchState>}
      {data?.count === 0 && <FetchState>{t.infoEmpty}</FetchState>}
      {data && data.results.length > 0 && (
        <ul className="info-list">
          {data.results.map((entry) => <li key={entry.slug}>
            <Link to={`/info/${encodeURIComponent(entry.slug)}`} className="info-list-link">
              <FileText size={18} aria-hidden="true" />
              <bdi>{localText(entry.title, locale)}</bdi>
              <Forward />
            </Link>
          </li>)}
        </ul>
      )}
      {(data?.previous || data?.next) && (
        <div className="pagination">
          {data.previous && <Link className="button button-secondary" to={page === 2 ? '/info' : `/info?page=${page - 1}`}>{labels.previous}</Link>}
          {data.next && <Link className="button button-secondary" to={`/info?page=${page + 1}`}>{labels.next}</Link>}
        </div>
      )}
    </PublicLayout>
  )
}

export function ContentPage() {
  const { locale } = usePreferences()
  const t = contentCopy[locale]
  const { slug = '' } = useParams()
  const { data, error, isPending, refetch } = useRead<PublicPage>(`content/${encodeURIComponent(slug)}/`)
  const title = data ? localText(data.title, locale) : t.info
  const body = data ? localText(data.body, locale) : ''
  const missing = error instanceof CatalogError && error.status === 404
  return (
    <PublicLayout title={missing ? copy[locale].notFound : title} description={body.slice(0, 155)}
      parent={{ name: t.info, path: '/info' }} noIndex={!data}>
      {isPending && <FetchState />}
      {error && <FetchState error={error} retry={missing ? undefined : () => void refetch()}>{missing ? t.missing : undefined}</FetchState>}
      {data && (
        <article className="info-paper">
          <PublishedDate value={data.published_at} />
          <p className="info-prose" dir="auto">{body}</p>
        </article>
      )}
    </PublicLayout>
  )
}

export function EquipmentGuide() {
  const { locale } = usePreferences()
  const t = contentCopy[locale]
  const { slug = '' } = useParams()
  const { search, state } = useLocation()
  const { data, error, isPending, refetch } = useRead<Guide>(`guides/${encodeURIComponent(slug)}/`)
  const name = data ? localText(data.names, locale) : ''
  const guide = data ? localText(data.guide, locale) : ''
  const missing = error instanceof CatalogError && error.status === 404
  return (
    <PublicLayout title={missing ? copy[locale].notFound : t.guide} description={guide.slice(0, 155)}
      parent={{ name: copy[locale].catalog, path: '/equipment' }} noIndex={!guide}>
      {isPending && <FetchState />}
      {error && <FetchState error={error} retry={missing ? undefined : () => void refetch()}>{missing ? t.missing : undefined}</FetchState>}
      {data && (
        <article className="info-paper">
          <h2 dir="auto">{name}</h2>
          <p className="info-prose" dir="auto">{guide || t.guideEmpty}</p>
          <Link className="text-link" to={`/equipment/${encodeURIComponent(slug)}${queryString(dateParams(new URLSearchParams(search)))}`} state={state}>
            {t.equipment}<Forward />
          </Link>
        </article>
      )}
    </PublicLayout>
  )
}

export function RentalPolicy() {
  const { locale } = usePreferences()
  const t = contentCopy[locale]
  const { data, error, isPending, refetch } = useRead<Policy>('policies/current/')
  const body = data?.policy ? localText(data.policy.terms, locale) : ''
  return (
    <PublicLayout title={t.policy} description={body.slice(0, 155)} noIndex={!body}>
      {isPending && <FetchState />}
      {error && <FetchState error={error} retry={() => void refetch()} />}
      {data?.policy && (
        <article className="info-paper">
          <PublishedDate value={data.policy.published_at} />
          <p className="info-prose" dir="auto">{body || t.policyEmpty}</p>
        </article>
      )}
      {data && !data.policy && <FetchState>{t.policyEmpty}</FetchState>}
    </PublicLayout>
  )
}

export function Headquarters() {
  const { locale } = usePreferences()
  const t = contentCopy[locale]
  const { data, error, isPending, refetch } = useHeadquarters()
  const calendar = data?.hours
  const fields = data && calendar ? [
    { label: t.address, value: data.pickup_address },
    { label: t.directions, value: data.pickup_directions },
    { label: t.timeZone, value: calendar.timezone },
    {
      label: t.days,
      value: calendar.workdays?.length ? new Intl.ListFormat(locale).format(calendar.workdays.map((day) => weekday(day, locale))) : '',
    },
    { label: t.hours, value: publicTimeRange(calendar.opens, calendar.closes, locale) },
    { label: t.pickupHours, value: publicTimeRange(calendar.pickup_start, calendar.pickup_end, locale) },
    { label: t.returnDue, value: calendar.return_due ? publicTime(calendar.return_due, locale) : '' },
  ].filter((field) => field.value?.trim()) : []
  const email = data?.contact_email?.trim()
  const hasDetails = fields.length > 0 || Boolean(email || calendar?.holidays?.length)
  return (
    <PublicLayout title={t.pickup} description={t.pickupIntro} noIndex={!hasDetails}>
      <p className="info-intro">{t.pickupIntro}</p>
      {isPending && <FetchState />}
      {error && <FetchState error={error} retry={() => void refetch()} />}
      {data && !hasDetails && <FetchState>{t.pickupEmpty}</FetchState>}
      {hasDetails && (
        <article className="info-paper">
          {(fields.length > 0 || email) && <dl className="pickup-facts">
            {fields.map(({ label, value }) => <div key={label}>
              <dt>{label}</dt><dd dir="auto">{value}</dd>
            </div>)}
            {email && <div><dt>{t.contact}</dt><dd>
              <a className="info-email" href={`mailto:${encodeURIComponent(email).replace('%40', '@')}`} dir="ltr">{email}</a>
            </dd></div>}
          </dl>}
          {Boolean(calendar?.holidays?.length) && (
            <details className="disclosure pickup-holidays">
              <summary><CalendarDays size={18} aria-hidden="true" /><span>{t.holidays}</span><ChevronDown size={17} aria-hidden="true" /></summary>
              <ul className="disclosure-content">
                {calendar?.holidays?.map((date) => <li key={date}><time dateTime={date}>{publicDate(date, locale)}</time></li>)}
              </ul>
            </details>
          )}
        </article>
      )}
    </PublicLayout>
  )
}
