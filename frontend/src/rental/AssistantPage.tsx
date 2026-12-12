import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Sparkles } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { dateParams, localText, queryString, useRead } from '../catalog/api'
import type { Availability, Bilingual, DateRange } from '../catalog/api'
import { FetchState, Forward } from '../catalog/ui'
import { useHeadquarters } from '../content/api'
import { copy } from '../copy'
import PageMeta from '../PageMeta'
import { usePreferences } from '../preferences'
import { formatMinorMoney, RentalError, rentalWrite } from './api'
import type { EquipmentPackage, NewLine, PackageVersion } from './api'
import { rentalCopy } from './copy'
import { AddToCart, UnitAmount } from './selection'
import './rental.css'

type Fact = { id: number; key: string; value: string }
type Suggestion = {
  contract: string
  mode: string
  session_id: string | null
  status: 'suggested' | 'clarification' | 'no_fit' | 'unavailable' | 'fallback'
  code: string
  compatibility: 'confirmed' | 'unknown' | 'incompatible' | 'not_applicable'
  availability: Availability
  questions: string[]
  items: {
    model: string; names: Bilingual; quantity: number; reason: string
    availability: Availability; daily_minor: string | null
  }[]
  rent_minor: string | null
  deposit_minor: string | null
  currency: string | null
}
type Review = { suggestion: Suggestion; brief: string; dates?: DateRange; packageVersion?: PackageVersion }
type BriefError = 'assistantInvalid' | 'datesInvalid' | 'factsInvalid' | 'budgetInvalid' | 'assistantUnavailable' | 'endFailed'

function validSlug(value: string | null) {
  return value && /^[A-Za-z0-9_-]{1,80}$/.test(value) ? value : undefined
}

function budgetInMinorUnits(text: string, exponent: number) {
  const digits = text.replace(/[٠-٩]/g, (digit) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)))
    .replace(/[۰-۹]/g, (digit) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit))).replace('٫', '.')
  if (!/^\d{1,10}(\.\d+)?$/.test(digits)) return undefined
  const [whole, fraction = ''] = digits.split('.')
  if (fraction.length > exponent) return undefined
  const value = BigInt(whole + fraction.padEnd(exponent, '0'))
  return value <= 2147483647n ? Number(value) : undefined
}

function toFacts(rows: Fact[]) {
  const pairs = rows.map(({ key, value }) => [key.trim(), value.trim()] as const)
  if (pairs.some(([key, value]) => !/^[A-Za-z0-9_-]{1,60}$/.test(key) || !value)
    || new Set(pairs.map(([key]) => key)).size !== pairs.length) return undefined
  return Object.fromEntries(pairs)
}

function Facts({ heading, values, change, disabled }: {
  heading: string; values: Fact[]; change: (values: Fact[]) => void; disabled: boolean
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const id = useRef(0)
  function edit(row: number, field: 'key' | 'value', text: string) {
    change(values.map((entry) => entry.id === row ? { ...entry, [field]: text } : entry))
  }
  return <fieldset disabled={disabled} className="assistant-facts">
    <legend>{heading}</legend>
    {values.map((row, index) => <div className="assistant-fact" key={row.id}>
      <label className="rental-field">{t.factKey}<input dir="ltr" required maxLength={60} value={row.key}
        onChange={(event) => edit(row.id, 'key', event.target.value)} /></label>
      <label className="rental-field">{t.factValue}<input dir="auto" required maxLength={80} value={row.value}
        onChange={(event) => edit(row.id, 'value', event.target.value)} /></label>
      <button className="button button-secondary" type="button" aria-label={`${t.remove} ${heading} ${new Intl.NumberFormat(locale).format(index + 1)}`}
        onClick={() => change(values.filter(({ id }) => id !== row.id))}>{t.remove}</button>
    </div>)}
    {values.length < 8 && <button className="button button-secondary" type="button"
      onClick={() => change([...values, { id: id.current++, key: '', value: '' }])}>{t.addFact}</button>}
  </fieldset>
}

function resultMessage(suggestion: Suggestion, t: typeof rentalCopy.en) {
  switch (suggestion.code) {
    case 'review_selection': return t.review
    case 'no_matching_items': return t.noFit
    case 'missing_specifications': return t.unknown
    case 'incompatible': return t.incompatible
    case 'capacity_unavailable': return t.capacity
    case 'budget_insufficient': return t.budgetExceeded
    case 'dates_required': return t.needsDates
    case 'currency_mismatch': return t.wrongCurrency
    case 'pricing_unavailable': return t.priceMissing
    case 'assistant_session_expired':
    case 'session_ended': return t.sessionExpired
    case 'assistant_busy': return t.busy
    case 'assistant_quota':
    case 'assistant_round_limit':
    case 'assistant_token_limit':
    case 'assistant_session_limit':
    case 'assistant_budget': return t.quota
    default: return t.assistantUnavailable
  }
}

function suggestedLines(review: Review, packageSlug?: string): NewLine[] {
  const { suggestion, packageVersion } = review
  if (suggestion.status !== 'suggested') return []
  if (!packageSlug) return suggestion.items.map(({ model, quantity }) => ({ model, quantity }))
  if (!packageVersion) return []
  const chosen = new Map(suggestion.items.map(({ model, quantity }) => [model, quantity]))
  const required = packageVersion.components.filter(({ essential }) => essential)
  if (required.some(({ model }) => !chosen.has(model))
    || suggestion.items.some(({ model, quantity }) => !packageVersion.components.some((part) => part.model === model && part.quantity === quantity))) {
    return []
  }
  return [{
    package: packageSlug, package_version: packageVersion.version, quantity: 1,
    excluded_optional: packageVersion.components.filter(({ model }) => !chosen.has(model)).map(({ model }) => model),
  }]
}

function Assistant({ initial, seedQuery, sector, packageSlug }: {
  initial: Partial<DateRange>; seedQuery: string; sector?: string; packageSlug?: string
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const hq = useHeadquarters()
  const pack = useRead<EquipmentPackage>(`catalog/packages/${encodeURIComponent(packageSlug ?? '')}/`, Boolean(packageSlug))
  const currency = hq.data?.currency
  const [task, setTask] = useState('')
  const [query, setQuery] = useState(seedQuery)
  const [start, setStart] = useState(initial.start_date ?? '')
  const [end, setEnd] = useState(initial.end_date ?? '')
  const [budget, setBudget] = useState('')
  const [owned, setOwned] = useState<Fact[]>([])
  const [required, setRequired] = useState<Fact[]>([])
  const [session, setSession] = useState<string>()
  const [review, setReview] = useState<Review>()
  const [busy, setBusy] = useState<'suggest' | 'end'>()
  const [message, setMessage] = useState<BriefError>()
  const [ended, setEnded] = useState(false)
  const brief = JSON.stringify([task, query, start, end, budget, owned, required, locale])
  const number = new Intl.NumberFormat(locale)
  const packageVersion = pack.data?.current_version
  const dates = start && end && end >= start ? { start_date: start, end_date: end } : undefined
  const browse = `/equipment${queryString({ ...dates, q: seedQuery, sector })}`
  const result = review?.suggestion
  const candidates = review ? suggestedLines(review, packageSlug) : []
  const resultCurrency = result && currency && result.currency === currency.code ? currency : undefined

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setEnded(false)
    setMessage(undefined)
    setReview(undefined)
    if (!task.trim()) { setMessage('assistantInvalid'); return }
    if ((start || end) && !dates) { setMessage('datesInvalid'); return }
    const ownedFacts = toFacts(owned)
    const requiredFacts = toFacts(required)
    if (!ownedFacts || !requiredFacts) { setMessage('factsInvalid'); return }
    const budgetMinor = currency ? budgetInMinorUnits(budget.trim(), currency.exponent) : undefined
    if (budget.trim() && budgetMinor === undefined) { setMessage('budgetInvalid'); return }
    setBusy('suggest')
    const body = {
      session_id: session, task: task.trim(), query: query.trim() || undefined, sector, package: packageSlug,
      ...dates, ...(budgetMinor === undefined ? {} : { budget_minor: budgetMinor, currency: currency?.code }),
      owned: owned.length ? [{ specifications: ownedFacts }] : [], required_specs: requiredFacts, language: locale,
    }
    try {
      const response = await rentalWrite<Suggestion>('assistant/suggestions/', 'POST', body, locale)
      if (response.mode !== 'local_fake' || response.contract !== 'assistant-local-v1') { setMessage('assistantUnavailable'); return }
      if (response.session_id) setSession(response.session_id)
      setReview({ suggestion: response, brief, dates, packageVersion })
    } catch (error) {
      if (error instanceof RentalError && error.body && typeof error.body === 'object' && 'mode' in error.body
        && error.body.mode === 'local_fake' && 'contract' in error.body && error.body.contract === 'assistant-local-v1') {
        setReview({ suggestion: error.body as Suggestion, brief, dates, packageVersion })
      } else {
        setMessage(error instanceof RentalError && error.status === 400 ? 'assistantInvalid' : 'assistantUnavailable')
      }
    } finally {
      setBusy(undefined)
    }
  }

  async function endTask() {
    if (busy) return
    setMessage(undefined)
    setBusy('end')
    try {
      if (session) await rentalWrite('assistant/sessions/end/', 'POST', { session_id: session }, locale)
      setSession(undefined)
      setTask('')
      setQuery(seedQuery)
      setStart(initial.start_date ?? '')
      setEnd(initial.end_date ?? '')
      setBudget('')
      setOwned([])
      setRequired([])
      setReview(undefined)
      setEnded(true)
    } catch {
      setMessage('endFailed')
    } finally {
      setBusy(undefined)
    }
  }

  return <div className="rental-body assistant-body">
    <section className="rental-surface">
      {packageSlug && <p className="muted">{t.packageSelection} <Link to={`/packages/${packageSlug}`}>
        <bdi>{packageVersion ? localText(packageVersion.labels, locale) : packageSlug}</bdi>
      </Link></p>}
      {pack.isError && packageSlug && <FetchState error={pack.error} retry={() => { void pack.refetch() }} />}
      <form className="assistant-form" onSubmit={(event) => { void submit(event) }}>
        <label className="rental-field">{t.task}
          <textarea required maxLength={600} rows={4} dir="auto" placeholder={t.taskPlaceholder} value={task}
            disabled={Boolean(busy)} onChange={(event) => setTask(event.target.value)} />
        </label>
        <p className="muted">{t.doNotShare}</p>
        {!packageSlug && <label className="rental-field">{t.query} <small className="muted">({t.optional})</small>
          <input dir="auto" maxLength={150} value={query} disabled={Boolean(busy)} onChange={(event) => setQuery(event.target.value)} />
        </label>}
        <div className="assistant-dates">
          <label className="date-field"><span>{g.pickup}</span>
            <input type="date" value={start} disabled={Boolean(busy)} onChange={(event) => setStart(event.target.value)} />
          </label>
          <label className="date-field"><span>{g.returnDate}</span>
            <input type="date" min={start || undefined} value={end} disabled={Boolean(busy)} onChange={(event) => setEnd(event.target.value)} />
          </label>
        </div>
        <label className="rental-field"><span>{t.budget} {currency && <bdi>{currency.code}</bdi>} <small className="muted">({t.optional})</small></span>
          <input maxLength={16} inputMode="decimal" value={budget} disabled={Boolean(busy || !currency)}
            placeholder={hq.isPending ? g.loading : currency ? undefined : t.currencyUnavailable} onChange={(event) => setBudget(event.target.value)} />
        </label>
        <details className="assistant-specs">
          <summary>{t.specs}</summary>
          <Facts heading={t.ownSpecs} values={owned} change={setOwned} disabled={Boolean(busy)} />
          <Facts heading={t.requiredSpecs} values={required} change={setRequired} disabled={Boolean(busy)} />
        </details>
        <div className="rental-actions">
          <button className="button button-primary" type="submit" disabled={Boolean(busy || (packageSlug && !packageVersion))}>
            <Sparkles size={17} aria-hidden="true" />{session ? t.suggestAgain : t.suggest}
          </button>
          <button className="button button-secondary" type="button" disabled={Boolean(busy)} onClick={() => { void endTask() }}>{t.end}</button>
        </div>
        {busy && <p role="status">{busy === 'suggest' ? t.suggesting : g.loading}</p>}
        {message && <p role="alert" className="field-error">{t[message]}</p>}
        {ended && <p role="status">{t.ended}</p>}
      </form>
    </section>
    <section className="rental-surface assistant-review" aria-label={t.review}>
      <p className="sr-only" role="status">{result ? resultMessage(result, t) : ''}</p>
      {result && review && <>
        <h2>{resultMessage(result, t)}</h2>
        {result.compatibility === 'confirmed' && <p>{t.fit}</p>}
        {result.questions.includes('specifications') && <p>{t.needsSpecs}</p>}
        {result.questions.includes('dates') && result.code !== 'dates_required' && <p>{t.needsDates}</p>}
        {result.items.length > 0 && <ul className="rental-components">
          {result.items.map((item) => <li key={item.model}>
            <div className="rental-component-main">
              <Link to={`/equipment/${item.model}${queryString(review.dates ?? {})}`}><bdi>{localText(item.names, locale)}</bdi></Link>
              <bdi>× {number.format(item.quantity)}</bdi>
            </div>
            <p className={`availability availability-${item.availability}`}>{g.availability[item.availability]}</p>
            {resultCurrency && <p>{g.dailyRate} <UnitAmount amount={formatMinorMoney(item.daily_minor, resultCurrency.code, resultCurrency.exponent, locale)} /></p>}
            {item.reason && <p className="muted" dir="auto">{item.reason}</p>}
          </li>)}
        </ul>}
        {resultCurrency && result.rent_minor !== null && result.deposit_minor !== null && <dl className="rental-totals">
          <div><dt>{t.rentalTotal}</dt><dd><UnitAmount amount={formatMinorMoney(result.rent_minor, resultCurrency.code, resultCurrency.exponent, locale)} /></dd></div>
          <div><dt>{t.depositTotal}</dt><dd><UnitAmount amount={formatMinorMoney(result.deposit_minor, resultCurrency.code, resultCurrency.exponent, locale)} /></dd></div>
        </dl>}
        {result.status === 'suggested' && (brief !== review.brief ? <p className="muted">{t.applyStale}</p>
          : candidates.length ? <><p className="muted">{t.applyHelp}</p>
            <AddToCart key={review.brief} label={t.apply} dates={review.dates} lines={candidates} /></>
            : <p className="field-error">{t.packageChanged}</p>)}
      </>}
      <Link className="text-link" to={browse}>{t.searchInstead}<Forward /></Link>
    </section>
  </div>
}

export default function AssistantPage() {
  const { locale } = usePreferences()
  const [params] = useSearchParams()
  const g = copy[locale]
  const t = rentalCopy[locale]
  return <div className="wrap inner-page rental-page">
    <PageMeta title={t.assistantTitle} noIndex />
    <div className="breadcrumbs"><Link to="/">{g.home}</Link><Forward /><span>{t.assistantTitle}</span></div>
    <header className="discovery-intro">
      <span className="package-icon"><Sparkles size={22} aria-hidden="true" /></span>
      <h1>{t.assistantLocal}</h1><p>{t.assistantIntro}</p>
    </header>
    <Assistant key={params.toString()} initial={dateParams(params)} seedQuery={(params.get('q') ?? '').slice(0, 150)}
      sector={validSlug(params.get('sector'))} packageSlug={validSlug(params.get('package'))} />
  </div>
}
