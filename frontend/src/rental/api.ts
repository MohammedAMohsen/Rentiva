import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { isPrototype } from '../catalog/api'
import type { Bilingual, DateRange, EquipmentImage } from '../catalog/api'
import type { Locale } from '../copy'
import { usePreferences } from '../preferences'
import { jsonBody, RequestError, useConnection } from '../requests'
import { assertSessionVersion, sessionRequest, sessionWrite, useSession } from '../account/session'

export { RequestError as RentalError }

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
export type CartContents = {
  revision: number; start_date: string | null; end_date: string | null; lines: CartLine[]
}
export type CartMerge = { id: string; guest: CartContents }
export type MergeSelection = { revision: number; merge_id: string; period: 'account' | 'guest'; keep_lines: string[] }
export type Cart = CartContents & {
  merges: CartMerge[]; merge_count: number; next_merge_page: number | null
  pending_quote?: { quote_id: string; expires_at: string } | null
  completed_booking_id?: string | null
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

export function rentalWrite<T>(path: string, method: 'POST' | 'PATCH', body: object, locale: Locale) {
  return sessionWrite<T>(path, locale, jsonBody(method, body))
}

export function useCart(mergePage = 1) {
  const { locale } = usePreferences()
  const { status, version } = useSession()
  const online = useConnection()
  const busy = useIsMutating({ mutationKey: ['edit-rental-cart', version] }) > 0
  const cart = useQuery({
    queryKey: ['rental-cart', version, mergePage],
    enabled: !isPrototype && !busy && online && (status === 'active' || status === 'guest'),
    staleTime: 20_000, retry: false, refetchOnWindowFocus: 'always', refetchOnReconnect: 'always',
    queryFn: ({ signal }) => sessionRequest<Cart>(`cart/?merge_page=${mergePage}`, locale, { signal }, 'optional'),
  })
  return { ...cart, data: online && !cart.isError ? cart.data : undefined, busy, online }
}

function useCartMutation<T>(write: (input: T, locale: Locale) => Promise<Cart>) {
  const client = useQueryClient()
  const { locale } = usePreferences()
  const { version } = useSession()
  const cartKey = ['rental-cart', version]
  const firstPage = [...cartKey, 1]
  return useMutation({
    mutationKey: ['edit-rental-cart', version],
    scope: { id: `edit-rental-cart-${version}` },
    networkMode: 'always', gcTime: 0, retry: false,
    async mutationFn(input: T) {
      await client.cancelQueries({ queryKey: cartKey })
      assertSessionVersion(version)
      return write(input, locale)
    },
    onSuccess: (cart) => {
      client.setQueriesData({ queryKey: firstPage, exact: true }, cart)
      void client.invalidateQueries({ predicate: ({ queryKey }) => queryKey[0] === cartKey[0]
        && queryKey[1] === version && queryKey[2] !== 1 })
    },
    onError: (error) => {
      if (error instanceof RequestError && error.status === 409 && error.body && typeof error.body === 'object'
        && 'cart' in error.body && error.body.cart && typeof error.body.cart === 'object'
        && 'lines' in error.body.cart && Array.isArray(error.body.cart.lines)) {
        client.setQueriesData({ queryKey: firstPage, exact: true }, error.body.cart)
      }
      void client.invalidateQueries({ queryKey: cartKey })
    },
  })
}

export function useCartEdit() {
  return useCartMutation((input: CartEdit, locale) => rentalWrite<Cart>('cart/', 'PATCH', input, locale))
}

export function useCartMerge() {
  return useCartMutation((input: MergeSelection, locale) => rentalWrite<Cart>('cart/merge/', 'POST', input, locale))
}

export function retainedLines(lines: CartLine[]) {
  return lines.map(({ id, quantity }) => ({ id, quantity }))
}

export function cartRevision(cart: Cart) {
  return { revision: cart.revision, expected_line_ids: cart.lines.map(({ id }) => id) }
}

export function cartDates(cart?: CartContents): Partial<DateRange> {
  if (cart?.start_date && cart.end_date) return { start_date: cart.start_date, end_date: cart.end_date }
  return {}
}

export function equipmentQuantityInCart(cart: CartContents | undefined, model: string) {
  return cart?.lines.reduce((quantity, line) => {
    if (line.model === model) return quantity + line.quantity
    if (line.excluded_optional.includes(model)) return quantity
    const component = line.components.find((part) => part.model === model)
    return quantity + (component?.quantity ?? 0) * line.quantity
  }, 0) ?? 0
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
