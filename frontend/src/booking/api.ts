import { useQuery, useQueryClient } from '@tanstack/react-query'
import { assertSessionVersion, sessionRequest, useSession } from '../account/session'
import type { Bilingual, EquipmentImage, Page } from '../catalog/api'
import type { Locale } from '../copy'
import { usePreferences } from '../preferences'
import type { Cart, CartPricing } from '../rental/api'
import { RequestError, useConnection } from '../requests'
import { isUncertain, moneyPost } from '../wallet/api'
import type { Balance } from '../wallet/api'

export type Contact = { name: string; phone: string; email: string }
export type Terms = {
  kind: 'personal' | 'organization'; organization_name?: string | null; contact: Contact
}
export type Item = CartPricing['items'][number] & {
  card_image?: EquipmentImage | null
  line_key?: string; model_id?: number; names?: Bilingual; package: string | null
  package_labels?: Bilingual; essential: boolean | null
  model_terms?: unknown; model_policy_id?: number | null
  segments?: { start_date: string; end_date: string; daily_minor: string; quantity: number }[]
}
export type RentalSnapshot = Omit<CartPricing, 'items'> & {
  start_date: string; end_date: string; items: Item[]
  pickup_starts_at: string; pickup_ends_at: string; return_due_at: string
  commercial_enabled: boolean; terms: unknown; policy_id: number | null
  cancellation: {
    full_refund_before_hours: number; later_fee: string
    grace_minutes?: number; grace_ends_at?: string
  }
}
export type Agreement = RentalSnapshot & Terms
export type QuoteSummary = {
  quote_id: string; revision: number; channel: 'cart' | 'phone'
  booking_id: string | null; superseded: boolean; cart_changed: boolean
  created_at: string; expires_at: string; expired: boolean
  currency: string; currency_exponent: number; rent_minor: string; deposit_minor: string
}
export type Quote = QuoteSummary & { agreement: Agreement }
export type BookingSummary = {
  booking_id: string; revision: number; state: string; created_at: string
  pickup_at: string; due_at: string; timezone: string | null; currency: string; currency_exponent: number
  rent_minor: string; deposit_minor: string; available_actions: string[]
}
export type Booking = BookingSummary & {
  quote_id: string | null; agreement: Agreement
  lines: { line_key: string; model_id: number; quantity: number; essential: boolean | null }[]
  difference: Difference | null
}
export type Dashboard = {
  timezone: string | null; upcoming: number; active: number; unread_notifications: number
  unseen_support_replies: number; open_settlements: number; bookings: BookingSummary[]; wallet: Balance
}
export type BookingRevision = { revision: number; state: string; action: string; happened_at: string }
export type ChangeAction = 'amend' | 'cancel'
export type ChangeRequest = { revision: number; action: ChangeAction; start_date?: string; end_date?: string
  quantities?: { line_key: string; quantity: number }[]; additions?: { model: string; quantity: number }[] }
export type Difference = {
  base_revision: number; currency: string; currency_exponent: number; agreement: Agreement
  fee_minor: string; rent_refund_minor: string; deposit_release_minor: string; new_rent_minor: string
  new_deposit_minor: string; amount_due_minor: string; wallet_credit_minor: string
  cancelled_days: { line_key: string; slot: number; start_date: string; end_date: string; daily_minor: string }[]
}
export type ChangePreview = { preview_id: string; action: ChangeAction; expires_at: string; difference: Difference }
export type CopyResult = { cart: Cart; copied_as_models: boolean }

export function useBookingRead<T>(path: string, enabled = true) {
  const { locale } = usePreferences()
  const { status, version } = useSession()
  const online = useConnection()
  return useQuery({
    queryKey: ['customer-bookings', version, path, locale],
    queryFn: ({ signal }) => {
      assertSessionVersion(version)
      return sessionRequest<T>(path, locale, { signal })
    },
    enabled: enabled && online && status === 'active',
    gcTime: 0, retry: false, refetchOnReconnect: 'always', refetchOnWindowFocus: true,
  })
}

export function useBookingPage<T>(path: string, page: number) {
  return useBookingRead<Page<T>>(`${path}?page=${page}`)
}

export function useBookingRefresh() {
  const client = useQueryClient()
  const { version } = useSession()
  return () => {
    for (const key of ['customer-bookings', 'rental-cart', 'money']) {
      void client.invalidateQueries({ queryKey: [key, version] })
    }
  }
}

export type Attempt =
  | { key: string; action: 'booking_confirm'; quote_id: string; revision: number }
  | { key: string; action: 'booking_change'; booking_id: string; preview_id: string }

export function savedAttempt(storage: string): Attempt | null {
  try {
    const result = JSON.parse(sessionStorage.getItem(storage) ?? 'null') as Attempt | null
    return result && /^[\da-f-]{36}$/i.test(result.key) ? result : null
  } catch { return null }
}

export async function submitBooking(attempt: Attempt, locale: Locale, resume: boolean) {
  const recover = () => sessionRequest<Booking>(`operations/${attempt.key}/?action=${attempt.action}`, locale)
  if (resume) {
    try {
      return await recover()
    } catch (error) {
      if (!(error instanceof RequestError) || error.status !== 404) throw error
    }
  }
  try {
    if (attempt.action === 'booking_confirm') {
      return await moneyPost<Booking>('bookings/', locale, { quote_id: attempt.quote_id, revision: attempt.revision }, attempt.key)
    }
    return await moneyPost<Booking>(`bookings/${attempt.booking_id}/changes/`, locale, { preview_id: attempt.preview_id }, attempt.key)
  } catch (error) {
    if (!isUncertain(error)) throw error
    try {
      return await recover()
    } catch {
      throw error
    }
  }
}

export function problemFields(error: unknown) {
  if (!(error instanceof RequestError) || !error.body || typeof error.body !== 'object') return {}
  if ('fields' in error.body && error.body.fields && typeof error.body.fields === 'object') return error.body.fields
  return error.body
}

export function problemAmount(error: unknown) {
  if (error instanceof RequestError && error.body && typeof error.body === 'object'
    && 'shortfall_minor' in error.body && typeof error.body.shortfall_minor === 'string') return error.body.shortfall_minor
}

export function problemPreview(error: unknown) {
  if (error instanceof RequestError && error.body && typeof error.body === 'object'
    && 'preview' in error.body && error.body.preview && typeof error.body.preview === 'object'
    && 'items' in error.body.preview && Array.isArray(error.body.preview.items)) return error.body.preview as RentalSnapshot
}
