import { useQuery } from '@tanstack/react-query'
import type { Locale } from '../copy'
import { usePreferences } from '../preferences'

export type Bilingual = Partial<Record<Locale, string>>
export type DateRange = { start_date: string; end_date: string }
export type Filters = Partial<DateRange> & { q?: string; sector?: string; ordering?: string; page?: string }
export type EquipmentImage = { position: number; labels: Bilingual; url: string }
export type Availability = 'not_checked' | 'available' | 'unavailable' | 'verification_unavailable'
export type Sector = { slug: string; labels: Bilingual; photo?: string }
export type Price = {
  daily_minor: string
  deposit_minor: string
  currency: string | null
  currency_exponent: number | null
}
export type Equipment = {
  slug: string
  sku: string
  names: Bilingual
  sector: string
  category: string
  brand: string
  price: Price
  card_image: EquipmentImage | null
  availability: Availability
  verified_quantity: number | null
  availability_checked_at: string | null
}
export type EquipmentDetail = Equipment & {
  description: Bilingual
  guide: Bilingual
  images: EquipmentImage[]
  specifications: { definition: { key: string; labels: Bilingual; unit: string }; value: string | number | boolean }[]
  accessories: { model: string; names: Bilingual; relation: string; quantity: number }[]
}
export type Page<T> = { results: T[]; count: number; next: string | null; previous: string | null }

export const isPrototype = import.meta.env.MODE === 'prototype'

export class CatalogError extends Error {
  constructor(readonly status: number) {
    super(`Catalog response: ${status}`)
  }
}

export function localText(value: Bilingual, locale: Locale) {
  return value[locale] || value[locale === 'ar' ? 'en' : 'ar'] || ''
}

export function dateParams(params: URLSearchParams): Partial<DateRange> {
  const start = params.get('start_date')
  const end = params.get('end_date')
  const pattern = /^\d{4}-\d{2}-\d{2}$/
  if (start && end && pattern.test(start) && pattern.test(end) && end >= start) {
    return { start_date: start, end_date: end }
  }
  return {}
}

export function queryString(values: Record<string, string | undefined>) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) {
    if (value) query.set(key, value)
  }
  return query.size ? `?${query}` : ''
}

async function read<T>(path: string, locale: Locale, signal: AbortSignal): Promise<T> {
  if (import.meta.env.MODE === 'prototype') {
    const { readPrototype } = await import('../../prototype/data')
    return readPrototype(path) as T
  }

  const response = await fetch(`/api/v1/${path}`, {
    headers: { Accept: 'application/json', 'Accept-Language': locale },
    credentials: 'omit',
    cache: 'no-store',
    signal,
  })
  if (!response.ok) throw new CatalogError(response.status)
  return response.json() as Promise<T>
}

function useRead<T>(path: string) {
  const { locale } = usePreferences()
  return useQuery({
    queryKey: ['public-read', path, locale],
    queryFn: ({ signal }) => read<T>(path, locale, signal),
  })
}

export const useSectors = () => useRead<Page<Sector>>('catalog/sectors/')
export const useCatalog = (filters: Filters) => useRead<Page<Equipment>>(`catalog/${queryString(filters)}`)
export const useEquipment = (slug: string, search: string) =>
  useRead<EquipmentDetail>(`catalog/${encodeURIComponent(slug)}/${search}`)
export const useOperatingStatus = () => useRead<{ rentals_enabled: boolean }>('operating-status/')

export function photoSource(url: string | undefined) {
  if (!url) return undefined
  if (isPrototype) return url
  try {
    const parsed = new URL(url, window.location.origin)
    if (['http:', 'https:'].includes(parsed.protocol)
        && /^\/api\/v1\/catalog\/images\/[0-9a-f-]{36}\/$/i.test(parsed.pathname)) {
      return parsed.pathname
    }
  } catch {
    return undefined
  }
}

export function formatMoney(price: Price, field: 'daily_minor' | 'deposit_minor', locale: Locale) {
  const { currency, currency_exponent: exponent } = price
  const minor = Number(price[field])
  // Catalog price versions are bounded signed 32-bit minor integers on the server.
  if (!currency || exponent === null || !Number.isSafeInteger(minor)) return null
  try {
    return new Intl.NumberFormat(locale, {
      style: 'currency',
      currency,
      currencyDisplay: locale === 'ar' ? 'code' : 'symbol',
      minimumFractionDigits: exponent,
      maximumFractionDigits: exponent,
    }).format(minor / (10 ** exponent))
  } catch {
    return null
  }
}
