import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { QueryClient } from '@tanstack/react-query'
import type { Locale } from '../copy'
import { usePreferences } from '../preferences'

export type Bilingual = Partial<Record<Locale, string>>
export type DateRange = { start_date: string; end_date: string }
export type Filters = Partial<DateRange> & {
  q?: string; sector?: string; category?: string; brand?: string; tag?: string; ordering?: string; page?: string
  price_min?: string; price_max?: string; spec_key?: string; spec_value?: string
  available_only?: string
}
export type EquipmentImage = { position: number; labels: Bilingual; url: string }
export type Availability = 'not_checked' | 'available' | 'unavailable' | 'verification_unavailable'
export type Sector = { id: number; slug: string; labels: Bilingual; photo?: string }
export type Category = { id: number; slug: string; sector: number; parent: number | null; labels: Bilingual }
export type Facet = { slug: string; labels: Bilingual }
export type Specification = { key: string; labels: Bilingual; category: number; unit: string; enum_values: string[] }
export type Price = {
  daily_minor: string | null
  deposit_minor: string | null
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
  constructor(readonly status: number, readonly code?: string) {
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
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => undefined)
    const code = body && typeof body === 'object' && 'code' in body && typeof body.code === 'string'
      ? body.code : undefined
    throw new CatalogError(response.status, code)
  }
  return response.json() as Promise<T>
}

function publicReadOptions<T>(path: string, locale: Locale) {
  return {
    queryKey: ['public-read', path, locale] as const,
    queryFn: ({ signal }: { signal: AbortSignal }) => read<T>(path, locale, signal),
  }
}

export function prefetchPackageDetail(client: QueryClient, slug: string, locale: Locale) {
  const options = publicReadOptions(`catalog/packages/${slug}/`, locale)
  client.setQueryDefaults(options.queryKey, { staleTime: 5_000, gcTime: 5_000 })
  return client.prefetchQuery(options)
}

export function useRead<T>(path: string, enabled = true) {
  const { locale } = usePreferences()
  return useQuery({
    ...publicReadOptions<T>(path, locale),
    enabled,
    // Public text is bilingual. Keep the same resource mounted while its language request refreshes.
    placeholderData: (previous, query) => query?.queryKey[1] === path ? previous : undefined,
  })
}

function useTaxonomy<T>(path: string, enabled = true) {
  const { locale } = usePreferences()
  return useQuery({
    queryKey: ['public-taxonomy', path, locale],
    enabled,
    staleTime: 30_000,
    gcTime: 60_000,
    queryFn: async ({ signal }) => {
      const [resource, search] = path.split('?')
      const result: T[] = []
      let page: number | null = 1
      while (page !== null) {
        const params = new URLSearchParams(search)
        params.set('page', String(page))
        const data: Page<T> = await read<Page<T>>(`${resource}?${params}`, locale, signal)
        result.push(...data.results)
        page = data.next ? page + 1 : null
      }
      return result
    },
  })
}

export const useSectors = () => useTaxonomy<Sector>('catalog/sectors/')
export const useCategories = (sector?: string, page?: string) =>
  useRead<Page<Category>>(`catalog/categories/${queryString({ sector, page })}`)
export const useCategoryOptions = (sector?: string) =>
  useTaxonomy<Category>(`catalog/categories/${queryString({ sector })}`, Boolean(sector))
export const useFacet = (name: 'brands' | 'tags', enabled: boolean) =>
  useTaxonomy<Facet>(`catalog/${name}/`, enabled)
export const useSpecifications = (category: Category | undefined, enabled: boolean) =>
  useTaxonomy<Specification>(`catalog/specifications/${queryString({ category: category?.slug })}`, enabled && Boolean(category))
export const useCatalog = (filters: Filters) => useRead<Page<Equipment>>(`catalog/${queryString(filters)}`)
export const useEquipment = (slug: string, search: string, enabled = true) =>
  useRead<EquipmentDetail>(`catalog/${encodeURIComponent(slug)}/${search}`, enabled)
export const useOperatingStatus = () => useRead<{ rentals_enabled: boolean; topups_enabled: boolean }>('operating-status/')

export function useLastCheckedPrices<T>(scope: string, checkedPrices: T | undefined) {
  const [previous, setPrevious] = useState({ scope, prices: checkedPrices })
  // Keep the last confirmed amounts while a different date range is being checked.
  const prices = checkedPrices ?? (previous.scope === scope ? previous.prices : undefined)
  if (previous.scope !== scope || previous.prices !== prices) setPrevious({ scope, prices })
  return prices
}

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
  const raw = price[field]
  if (!raw) return null
  const minor = Number(raw)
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
