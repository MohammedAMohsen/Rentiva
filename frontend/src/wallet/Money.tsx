import { usePreferences } from '../preferences'
import { formatMinorMoney } from '../rental/api'

export function Money({ value, unit, signed, compactUnit }: {
  value: string; unit: { currency: string | null; exponent: number | null }; signed?: boolean; compactUnit?: boolean
}) {
  const { locale } = usePreferences()
  const negative = value.startsWith('-')
  const formatted = formatMinorMoney(value.replace(/^-/, ''), unit.currency, unit.exponent, locale)
  const sign = negative ? '−' : signed && value !== '0' ? '+' : ''
  const text = formatted ? sign + formatted.replace(/[\u061c\u200e\u200f]/g, '') : '—'
  // Keep the formatted amount intact. Only de-emphasize an explicit trailing currency code.
  const suffix = compactUnit && unit.currency && text.endsWith(unit.currency) ? unit.currency : ''
  return <bdi dir="ltr" className="money-value">
    {suffix ? <>{text.slice(0, -suffix.length)}<small>{suffix}</small></> : text}
  </bdi>
}
