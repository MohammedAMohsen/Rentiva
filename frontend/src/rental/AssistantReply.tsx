import { Link } from 'react-router-dom'
import { localText, queryString } from '../catalog/api'
import type { Availability, Bilingual, DateRange } from '../catalog/api'
import type { HeadquartersData } from '../content/api'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { formatMinorMoney } from './api'
import type { NewLine, PackageVersion } from './api'
import { AssistantCartSelection } from './AssistantCartSelection'
import { rentalCopy } from './copy'
import { DateSpan, UnitAmount } from './selection'

export type Suggestion = {
  contract: string
  mode: string
  session_id: string | null
  status: 'suggested' | 'clarification' | 'no_fit' | 'unavailable' | 'fallback'
  code: string
  reply?: string
  next_question?: string
  follow_ups?: string[]
  project_changed?: boolean
  limit_window?: 'minute' | 'day'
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
export type Review = { suggestion: Suggestion; brief: string; dates?: DateRange; packageVersion?: PackageVersion }
export type BriefError = 'assistantInvalid' | 'datesInvalid' | 'factsInvalid' | 'budgetInvalid' | 'assistantUnavailable' | 'endFailed'

export function resultMessage(suggestion: Suggestion, t: typeof rentalCopy.en) {
  switch (suggestion.code) {
    case 'review_selection': return t.review
    case 'catalog_options': return t.catalogOptions
    case 'details_required': return t.needsTask
    case 'pickup_info': return t.pickupGuide
    case 'rental_policy_info': return t.policyGuide
    case 'store_help': return t.storeGuide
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
      if (suggestion.limit_window === 'minute') return t.minuteQuota
      if (suggestion.limit_window === 'day') return t.dailyQuota
      return t.quota
    case 'assistant_token_limit':
    case 'assistant_session_limit': return t.sessionQuota
    case 'assistant_round_limit':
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
  const first = required[0]
  const kits = first ? (chosen.get(first.model) ?? 0) / first.quantity : 0
  if (!Number.isInteger(kits) || kits < 1 || required.some(({ model }) => !chosen.has(model))
    || suggestion.items.some(({ model, quantity }) => !packageVersion.components.some((part) => part.model === model && part.quantity * kits === quantity))) {
    return []
  }
  return [{
    package: packageSlug, package_version: packageVersion.version, quantity: kits,
    excluded_optional: packageVersion.components.filter(({ model }) => !chosen.has(model)).map(({ model }) => model),
  }]
}

export function AssistantReply({ review, currency, hours, packageSlug, latest, busy, currentOptions, onFollowUp }: {
  review: Review; currency?: { code: string; exponent: number } | null; packageSlug?: string
  hours?: HeadquartersData['hours']
  latest: boolean; busy: boolean; currentOptions: boolean; onFollowUp: (text: string) => void
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const result = review.suggestion
  const candidates = suggestedLines(review, packageSlug)
  const resultCurrency = currency && result.currency === currency.code ? currency : undefined
  const number = new Intl.NumberFormat(locale)
  const needsDates = result.questions.includes('dates') && result.code !== 'dates_required'

  return <>
    <p className={result.reply ? 'chat-reply-text' : 'chat-reply-title'} dir="auto">{result.reply || resultMessage(result, t)}</p>
    {result.code === 'pickup_info' && <Link className="text-link" to="/pickup">{g.pickupInfo}</Link>}
    {result.code === 'rental_policy_info' && <Link className="text-link" to="/rental-policy">{t.openPolicy}</Link>}
    {result.code === 'store_help' && <Link className="text-link" to="/info">{g.information}</Link>}
    {result.compatibility === 'confirmed' && <p>{t.fit}</p>}
    {result.questions.includes('specifications') && <p>{t.needsSpecs}</p>}
    {result.items.length > 0 && <ul className="rental-components">
      {result.items.map((item) => <li key={item.model}>
        <div className="rental-component-main">
          <Link to={`/equipment/${item.model}${queryString(review.dates ?? {})}`}><bdi>{localText(item.names, locale)}</bdi></Link>
          <bdi>× {number.format(item.quantity)}</bdi>
        </div>
        {(!needsDates || item.availability !== 'not_checked') && (
          <p className={`availability availability-${item.availability}`}>{g.availability[item.availability]}</p>
        )}
        {resultCurrency && <p>{g.dailyRate} <UnitAmount amount={formatMinorMoney(item.daily_minor, resultCurrency.code, resultCurrency.exponent, locale)} /></p>}
        {result.mode !== 'groq' && item.reason && <p className="muted" dir="auto">{item.reason}</p>}
      </li>)}
    </ul>}
    {resultCurrency && result.rent_minor !== null && result.deposit_minor !== null && <dl className="rental-totals">
      {review.dates && <div><dt>{t.rentalDates}</dt><dd><DateSpan start={review.dates.start_date} end={review.dates.end_date} /></dd></div>}
      <div><dt>{t.rentalTotal}</dt><dd><UnitAmount amount={formatMinorMoney(result.rent_minor, resultCurrency.code, resultCurrency.exponent, locale)} /></dd></div>
      <div><dt>{t.depositTotal}</dt><dd><UnitAmount amount={formatMinorMoney(result.deposit_minor, resultCurrency.code, resultCurrency.exponent, locale)} /></dd></div>
    </dl>}
    {result.next_question && <p dir="auto">{result.next_question}</p>}
    {needsDates && <p className="muted">{t.needsDates}</p>}
    {latest && result.status === 'suggested' && <>
      {!currentOptions && <p className="muted">{t.applyStale}</p>}
      <div className="chat-application" hidden={busy || !currentOptions}>
        {candidates.length ? <AssistantCartSelection dates={review.dates} hours={hours} candidates={candidates.map((line) => ({
          line,
          name: 'model' in line
            ? localText(result.items.find((item) => item.model === line.model)?.names ?? {}, locale) || line.model
            : localText(review.packageVersion?.labels ?? {}, locale) || line.package,
        }))} />
          : <p className="field-error">{t.packageChanged}</p>}
      </div>
    </>}
    {latest && result.follow_ups && result.follow_ups.length > 0 && <ul className="assistant-follow-ups" aria-label={t.followUps}>
      {result.follow_ups.map((text) => <li key={text}>
        <button type="button" className="chat-starter" dir="auto" disabled={busy} onClick={() => onFollowUp(text)}>{text}</button>
      </li>)}
    </ul>}
  </>
}
