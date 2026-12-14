import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { isPrototype } from '../catalog/api'
import type { Bilingual, DateRange, EquipmentImage } from '../catalog/api'
import type { Locale } from '../copy'
import { usePreferences } from '../preferences'

export type PackageComponent = { model: string; names: Bilingual | null; quantity: number; essential: boolean }
export type PackageVersion = { version: number; labels: Bilingual; description: Bilingual; components: PackageComponent[] }
export type EquipmentPackage = { slug: string; current_version: PackageVersion }
export type CartLine = {
  id: string; model: string | null; package: string | null; package_version: number | null
  quantity: number; excluded_optional: string[]; labels: Bilingual | null; card_image?: EquipmentImage | null
  components: (PackageComponent & { card_image?: EquipmentImage | null })[]
}
type CartItemPreview = {
  cart_line: string; model: string; quantity: number; availability: 'available' | 'unavailable' | 'verification_unavailable'
  requested_model_quantity: number; verified_model_quantity: number | null
  daily_minor?: string; rent_minor?: string; deposit_minor?: string
}
export type CartPricing = {
  checked_at: string; days: number; currency: string; currency_exponent: number; timezone: string
  rent_minor: string; deposit_minor: string; items: CartItemPreview[]
}
export type Cart = {
  revision: number; start_date: string | null; end_date: string | null; lines: CartLine[]
  preview: CartPricing | { code: string; detail?: string; fields?: unknown } | null
}
export type NewLine = { model: string; quantity: number } | {
  package: string; package_version: number; quantity: number; excluded_optional: string[]
}
type CartEdit = {
  revision: number
  expected_line_ids: string[]
  lines?: ({ id: string; quantity: number; excluded_optional?: string[] } | NewLine)[]
} & (DateRange | { start_date: null; end_date: null } | { start_date?: never; end_date?: never })

export class RentalError extends Error {
  constructor(readonly status: number, readonly body?: unknown) {
    super(`Rental response: ${status}`)
  }
}

export async function rentalRequest<T>(path: string, locale: Locale, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers)
  headers.set('Accept', 'application/json')
  headers.set('Accept-Language', locale)
  const response = await fetch(`/api/v1/${path}`, { ...options, headers, credentials: 'same-origin', cache: 'no-store' })
  if (response.status === 204) return undefined as T
  const body: unknown = await response.json().catch(() => undefined)
  if (!response.ok || body === undefined) throw new RentalError(response.status, body)
  return body as T
}

export async function rentalWrite<T>(path: string, method: 'POST' | 'PATCH', body: object, locale: Locale) {
  const write = async () => {
    const bootstrap = () => rentalRequest<{ csrfToken: string }>('auth/csrf/', locale)
    const { csrfToken } = await (navigator.locks ? navigator.locks.request('rentiva-csrf', bootstrap) : bootstrap())
    return rentalRequest<T>(path, locale, {
      method, body: JSON.stringify(body), headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
    })
  }
  // Each resource has its own guest cookie and can progress independently.
  const resource = path.startsWith('assistant/') ? 'assistant' : 'cart'
  return navigator.locks ? navigator.locks.request(`rentiva-${resource}-write`, write) : write()
}

const cartKey = ['rental-cart', 'guest'] as const
const cartEditKey = ['edit-rental-cart', 'guest'] as const

export function useCart() {
  const { locale } = usePreferences()
  const busy = useIsMutating({ mutationKey: cartEditKey }) > 0
  const cart = useQuery({
    queryKey: cartKey, enabled: !isPrototype && !busy, staleTime: 20_000, gcTime: 0, retry: false,
    refetchOnWindowFocus: 'always',
    queryFn: ({ signal }) => rentalRequest<Cart>('cart/', locale, { signal }),
  })
  return { ...cart, busy }
}

export function useCartEdit() {
  const client = useQueryClient()
  const { locale } = usePreferences()
  return useMutation({
    mutationKey: cartEditKey,
    networkMode: 'always',
    gcTime: 0,
    retry: false,
    async mutationFn(edit: CartEdit) {
      await client.cancelQueries({ queryKey: cartKey })
      return rentalWrite<Cart>('cart/', 'PATCH', edit, locale)
    },
    onSuccess: (cart) => { client.setQueryData(cartKey, cart) },
    onError: (error) => {
      if (error instanceof RentalError && error.status === 409 && error.body && typeof error.body === 'object'
        && 'cart' in error.body && error.body.cart && typeof error.body.cart === 'object'
        && 'lines' in error.body.cart && Array.isArray(error.body.cart.lines)) {
        client.setQueryData(cartKey, error.body.cart)
      } else {
        // A lost response may have committed. Refresh before offering another write.
        void client.invalidateQueries({ queryKey: cartKey })
      }
    },
  })
}

export function retainedLines(lines: CartLine[]) {
  return lines.map(({ id, quantity }) => ({ id, quantity }))
}

export function cartRevision(cart: Cart) {
  return { revision: cart.revision, expected_line_ids: cart.lines.map(({ id }) => id) }
}

export function cartDates(cart?: Cart): Partial<DateRange> {
  if (cart?.start_date && cart.end_date) return { start_date: cart.start_date, end_date: cart.end_date }
  return {}
}

export function formatMinorMoney(raw: string | null | undefined, currency: string | null, exponent: number | null, locale: Locale) {
  if (!raw || !/^\d+$/.test(raw) || !currency || exponent === null) return null
  try {
    const digits = BigInt(raw)
    const divisor = 10n ** BigInt(exponent)
    const formatter = new Intl.NumberFormat(locale, {
      style: 'currency', currency, currencyDisplay: locale === 'ar' ? 'code' : 'symbol',
      minimumFractionDigits: exponent, maximumFractionDigits: exponent,
    })
    if (!exponent) return formatter.format(digits)
    const fraction = new Intl.NumberFormat(locale, { minimumIntegerDigits: exponent, useGrouping: false }).format(digits % divisor)
    return formatter.formatToParts(digits / divisor).map((part) => part.type === 'fraction' ? fraction : part.value).join('')
  } catch {
    return null
  }
}
