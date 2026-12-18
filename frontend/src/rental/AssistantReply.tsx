import { Link } from 'react-router-dom'
import { localText, queryString } from '../catalog/api'
import type { Availability, Bilingual, DateRange, EquipmentImage } from '../catalog/api'
import { EquipmentPhoto } from '../catalog/ui'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { formatMinorMoney } from './api'
import type { NewLine, PackageVersion } from './api'
import { RentalRates, RentalSelection } from './RentalSelection'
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
  related_package?: { slug: string; labels: Bilingual }
  rental_details?: Partial<DateRange> & { budget_text?: string; budget_minor?: number; currency?: string }
  limit_window?: 'minute' | 'day'
  compatibility: 'confirmed' | 'unknown' | 'incompatible' | 'not_applicable'
  availability: Availability
  questions: string[]
  items: {
    model: string; names: Bilingual; quantity: number; reason: string
    availability: Availability; daily_minor: string | null
    card_image?: EquipmentImage | null; deposit_per_unit_minor?: string | null
  }[]
  rent_minor: string | null
  deposit_minor: string | null
  currency: string | null
}
export type Review = { suggestion: Suggestion; brief: string; dates?: DateRange; packageVersion?: PackageVersion }
export type BriefError = 'assistantInvalid' | 'datesInvalid' | 'factsInvalid' | 'budgetInvalid' | 'assistantUnavailable' | 'endFailed' | 'waitExpired'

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
    case 'dates_required': return t.dateHint
    case 'no_cheaper': return t.noCheaper
    case 'no_alternative': return t.noAlternative
    case 'package_required': return t.packageRequired
    case 'budget_unclear': return t.budgetInvalid
    case 'invalid_period': return t.invalidPeriod
    case 'availability_unknown': return t.availabilityUnknown
    case 'timeout': return t.waitExpired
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

export function AssistantReply({ review, currency, packageSlug, latest, busy, currentOptions, onFollowUp }: {
  review: Review; currency?: { code: string; exponent: number } | null; packageSlug?: string
  latest: boolean; busy: boolean; currentOptions: boolean; onFollowUp: (text: string) => void
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const result = review.suggestion
  const candidates = suggestedLines(review, packageSlug)
  const resultCurrency = currency && result.currency === currency.code ? currency : undefined
  const number = new Intl.NumberFormat(locale)
  const canReview = latest && currentOptions && !busy && result.status === 'suggested'
  const amount = (minor?: string | null) => resultCurrency
    ? formatMinorMoney(minor ?? null, resultCurrency.code, resultCurrency.exponent, locale) : null
  const needsDates = result.questions.includes('dates') && result.code !== 'dates_required'

  return <>
    <p className={result.reply ? 'chat-reply-text' : 'chat-reply-title'} dir="auto">{result.reply || resultMessage(result, t)}</p>
    {(result.code === 'pickup_info' || result.code === 'published_details') && <Link className="text-link" to="/pickup">{g.pickupInfo}</Link>}
    {result.code === 'rental_policy_info' && <Link className="text-link" to="/rental-policy">{t.openPolicy}</Link>}
    {result.code === 'store_help' && <Link className="text-link" to="/info">{g.information}</Link>}
    {result.compatibility === 'confirmed' && <p>{t.fit}</p>}
    {result.questions.includes('specifications') && <p>{t.needsSpecs}</p>}
    {packageSlug && review.dates && result.items.length > 0 && <p className="muted">{t.originalAvailability}</p>}
    {result.items.length > 0 && <ul className="rental-components">
      {result.items.map((item) => {
        const name = localText(item.names, locale) || item.model
        const line = candidates.find((candidate) => 'model' in candidate && candidate.model === item.model)
        const editing = Boolean(line && canReview)
        const availability = <p className={`availability availability-${item.availability}`}>{g.availability[item.availability]}</p>
        return <li className="rental-panel chat-equipment-card" key={item.model}>
          <Link className="chat-equipment-link" to={`/equipment/${item.model}${queryString(review.dates ?? {})}`}>
            <div className="chat-equipment-photo">
              <EquipmentPhoto key={item.card_image?.url} photo={item.card_image ?? null} />
            </div>
            <bdi>{name}</bdi>
          </Link>
          <RentalRates daily={amount(item.daily_minor)} deposit={amount(item.deposit_per_unit_minor)} />
          {!editing && <p className="muted">{g.quantity} <bdi>{number.format(item.quantity)}</bdi></p>}
          {!editing && item.availability !== 'not_checked' && availability}
          {line && canReview && <RentalSelection line={line} dates={review.dates}
            status={(changed) => changed ? <p className="detail-help">{t.selectionNeedsCheck}</p>
              : item.availability !== 'not_checked' ? availability : null} />}
          {result.mode !== 'groq' && item.reason && <p className="muted" dir="auto">{item.reason}</p>}
        </li>
      })}
    </ul>}
    {resultCurrency && result.rent_minor !== null && result.deposit_minor !== null && <dl className="rental-totals">
      {review.dates && <div><dt>{t.rentalDates}</dt><dd><DateSpan start={review.dates.start_date} end={review.dates.end_date} /></dd></div>}
      <div><dt>{t.rentalTotal}</dt><dd><UnitAmount amount={formatMinorMoney(result.rent_minor, resultCurrency.code, resultCurrency.exponent, locale)} /></dd></div>
      <div><dt>{t.depositTotal}</dt><dd><UnitAmount amount={formatMinorMoney(result.deposit_minor, resultCurrency.code, resultCurrency.exponent, locale)} /></dd></div>
    </dl>}
    {result.rent_minor !== null && <p className="muted">{t.originalEstimate}</p>}
    {result.related_package && <Link className="text-link" to={`/packages/${result.related_package.slug}${queryString(review.dates ?? {})}`}>
      {t.packageSelection} · <bdi>{localText(result.related_package.labels, locale)}</bdi>
    </Link>}
    {result.next_question && <p dir="auto">{result.next_question}</p>}
    {needsDates && !canReview && <p className="muted">{t.pendingDates}</p>}
    {latest && result.status === 'suggested' && !currentOptions && <p className="muted">{t.applyStale}</p>}
    {canReview && packageSlug && (candidates[0]
      ? <div className="rental-panel"><RentalSelection line={candidates[0]} dates={review.dates} /></div>
      : <p className="field-error">{t.packageChanged}</p>)}
    {latest && result.follow_ups && result.follow_ups.length > 0 && <ul className="assistant-follow-ups" aria-label={t.followUps}>
      {result.follow_ups.map((text) => <li key={text}>
        <button type="button" className="chat-starter" dir="auto" disabled={busy} onClick={() => onFollowUp(text)}>{text}</button>
      </li>)}
    </ul>}
  </>
}
