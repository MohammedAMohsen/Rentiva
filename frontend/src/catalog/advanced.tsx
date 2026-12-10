import { useState } from 'react'
import { usePreferences } from '../preferences'
import { copy } from '../copy'
import type { Filters, Specification } from './api'
import { localText } from './api'

type Currency = { code: string; exponent: number }

function minorUnits(raw: string, exponent: number) {
  const text = raw.trim().replace(/[٠-٩۰-۹]/g, (digit) => String(digit.charCodeAt(0) & 0xf)).replace(/[٫,]/g, '.')
  if (!text) return ''
  const parts = /^(\d+)(?:\.(\d+))?$/.exec(text)
  if (!parts || (parts[2]?.length ?? 0) > exponent) return null
  const value = Number(parts[1] + (parts[2] ?? '').padEnd(exponent, '0'))
  return Number.isSafeInteger(value) && value <= 2147483647 ? String(value) : null
}

function majorUnits(minor: string | undefined, exponent: number) {
  return minor ? String(Number(minor) / 10 ** exponent) : ''
}

export function PriceBounds({ currency, filters, update }: {
  currency: Currency; filters: Filters; update: (values: Partial<Filters>) => void
}) {
  const t = copy[usePreferences().locale]
  const [invalid, setInvalid] = useState(false)
  return (
    <form className="price-bounds" onSubmit={(event) => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      const min = minorUnits(String(data.get('min')), currency.exponent)
      const max = minorUnits(String(data.get('max')), currency.exponent)
      const bad = min === null || max === null || Boolean(min && max && Number(min) > Number(max))
      setInvalid(bad)
      if (!bad) update({ price_min: min, price_max: max })
    }}>
      <fieldset>
        <legend>{t.priceRange} <bdi>({currency.code})</bdi></legend>
        <div className="price-bound-inputs">
          <label>{t.lowerPrice}<input name="min" dir="ltr" inputMode="decimal" maxLength={16}
            defaultValue={majorUnits(filters.price_min, currency.exponent)} /></label>
          <label>{t.upperPrice}<input name="max" dir="ltr" inputMode="decimal" maxLength={16}
            defaultValue={majorUnits(filters.price_max, currency.exponent)} /></label>
        </div>
      </fieldset>
      {invalid && <p className="field-error" role="alert">{t.priceRangeError}</p>}
      <button className="button button-secondary" type="submit">{t.applyFilters}</button>
    </form>
  )
}

export function SpecificationFilter({ options, filters, update }: {
  options: Specification[]; filters: Filters; update: (values: Partial<Filters>) => void
}) {
  const { locale } = usePreferences()
  const t = copy[locale]
  const [key, setKey] = useState(filters.spec_key ?? options[0].key)
  const selected = options.find((option) => option.key === key)
  const selectedValue = key === filters.spec_key ? filters.spec_value : ''
  return (
    <form className="spec-filter" onSubmit={(event) => {
      event.preventDefault()
      const value = String(new FormData(event.currentTarget).get('value')).trim()
      update({ spec_key: value ? key : '', spec_value: value })
    }}>
      <label className="catalog-select">{t.specs}
        <select value={key} onChange={(event) => setKey(event.target.value)}>
          {options.map((option) => <option key={option.key} value={option.key}>{localText(option.labels, locale)}</option>)}
        </select>
      </label>
      <label className="catalog-select">{t.specValue} {selected?.unit && <bdi>({selected.unit})</bdi>}
        {selected?.enum_values.length ? (
          <select key={key} name="value" defaultValue={selectedValue}>
            <option value="">{t.allOptions}</option>
            {selected.enum_values.map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        ) : <input key={key} name="value" dir="auto" maxLength={150} defaultValue={selectedValue} />}
      </label>
      <button type="submit" className="button button-secondary">{t.applyFilters}</button>
    </form>
  )
}
