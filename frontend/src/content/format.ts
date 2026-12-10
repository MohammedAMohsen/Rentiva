import type { Locale } from '../copy'

export function publicDate(value: string, locale: Locale) {
  const date = new Date(value)
  return Number.isNaN(date.valueOf())
    ? value
    : new Intl.DateTimeFormat(locale, { dateStyle: 'long', timeZone: 'UTC' }).format(date)
}

export function weekday(value: number, locale: Locale) {
  // Django's workday numbers start on Monday. January 1, 2024 is a Monday.
  const date = new Date(Date.UTC(2024, 0, 1 + value))
  return new Intl.DateTimeFormat(locale, { weekday: 'long', timeZone: 'UTC' }).format(date)
}

export function publicTime(value: string, locale: Locale) {
  // Treat the value as a local clock reading at headquarters without converting zones.
  const date = new Date(`2000-01-01T${value}Z`)
  return Number.isNaN(date.valueOf())
    ? value
    : new Intl.DateTimeFormat(locale, { hour: 'numeric', minute: '2-digit', timeZone: 'UTC' }).format(date)
}

export function publicTimeRange(start: string | null, end: string | null, locale: Locale) {
  return start && end ? `${publicTime(start, locale)} – ${publicTime(end, locale)}` : ''
}
