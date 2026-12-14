import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { rentalCopy } from './copy'

type Fact = { id: number; key: string; value: string }
export type ChatOptions = {
  query: string; start: string; end: string; budget: string; owned: Fact[]; required: Fact[]
}

export function budgetInMinorUnits(text: string, exponent: number) {
  const digits = text.replace(/[٠-٩]/g, (digit) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)))
    .replace(/[۰-۹]/g, (digit) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit))).replace('٫', '.')
  if (!/^\d{1,10}(\.\d+)?$/.test(digits)) return undefined
  const [whole, fraction = ''] = digits.split('.')
  if (fraction.length > exponent) return undefined
  const value = BigInt(whole + fraction.padEnd(exponent, '0'))
  return value <= 2147483647n ? Number(value) : undefined
}

export function toFacts(rows: Fact[]) {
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
  const nextId = Math.max(-1, ...values.map(({ id }) => id)) + 1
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
      onClick={() => change([...values, { id: nextId, key: '', value: '' }])}>{t.addFact}</button>}
  </fieldset>
}

export function AssistantOptions({ options, change, packageSlug, currency, currencyLoading, busy }: {
  options: ChatOptions; change: (options: ChatOptions) => void; packageSlug?: string
  currency?: string; currencyLoading: boolean; busy: boolean
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const { query, start, end, budget, owned, required } = options

  return <div className="assistant-form">
    <div className="assistant-basic-options">
      <label className="date-field field-shell"><span>{g.pickup}</span>
        <input type="date" value={start} disabled={busy} onChange={(event) => change({ ...options, start: event.target.value })} />
      </label>
      <label className="date-field field-shell"><span>{g.returnDate}</span>
        <input type="date" min={start || undefined} value={end} disabled={busy} onChange={(event) => change({ ...options, end: event.target.value })} />
      </label>
      <label className="date-field field-shell assistant-budget">
        <span>{t.budget} {currency && <bdi>{currency}</bdi>} <small>({t.optional})</small></span>
        <input maxLength={16} inputMode="decimal" value={budget} disabled={Boolean(busy || !currency)}
          placeholder={currencyLoading ? g.loading : currency ? undefined : t.currencyUnavailable}
          onChange={(event) => change({ ...options, budget: event.target.value })} />
      </label>
    </div>
    <details className="assistant-specs">
      <summary>{packageSlug ? t.specs : t.chatSearchAndSpecs}</summary>
      {!packageSlug && <label className="rental-field">
        <span>{t.query} <small className="muted">({t.optional})</small></span>
        <input dir="auto" maxLength={150} value={query} disabled={busy}
          onChange={(event) => change({ ...options, query: event.target.value })} />
      </label>}
      <Facts heading={t.ownSpecs} values={owned} change={(owned) => change({ ...options, owned })} disabled={busy} />
      <Facts heading={t.requiredSpecs} values={required} change={(required) => change({ ...options, required })} disabled={busy} />
    </details>
  </div>
}
