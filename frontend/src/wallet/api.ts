import { useQuery } from '@tanstack/react-query'
import { sessionBlob, sessionRequest, useSession } from '../account/session'
import type { Page } from '../catalog/api'
import type { Locale } from '../copy'
import { jsonBody, RequestError, useConnection } from '../requests'
import { useStaffEntry } from '../staff/entry'
import { staffFinancialRequest } from '../staff/verification'

export type Currency = { currency: string; exponent: number }
export type Balance = { currency: string | null; exponent: number | null; available_minor: string; held_minor: string }
export type Entry = { id: string; kind: string; delta_available: string; delta_held: string; original_entry_id: string | null; created_at: string }
export type Topup = Currency & {
  id: string; state: string; requested_minor: string; verified_minor: string | null
  submitted_reference: string; rejection_reason: string; created_at: string; closed_at: string | null
}
export type Proof = { download_url: string; download_reference: string; expires_at: string }
export type TopupChannel = { id: string | null; institution: string; institution_name: string; receiving_account: string; beneficiary: string }
export type TopupInstructions = { channel: TopupChannel | null }
export type TopupDetail = Topup & {
  channel: TopupChannel; review_status: 'waiting_for_transfer' | 'customer_confirmation_required' | null
  proof: Proof | null; reversed_minor: string | null; correction_remainder_minor: string | null
}
export type Review = {
  id: string; institution: string; receiving_account: string; currency: string; reference: string
  amount_minor: string | null; transferred_on: string | null; customer_confirmed: boolean
  note: string; matched: boolean; reviewed_at: string
}
export type StaffTopup = TopupDetail & { customer_email: string; review: Review | null; correction_reason: string | null }
export type TopupCorrectionPreview = { deductible_minor: string; held_minor: string; remainder_minor: string }
export type Refund = Currency & { id: string; state: string; amount_minor: string; created_at: string; closed_at: string | null }
type Attempt = { send_reference: string; destination_id: string; started_at: string; reported_outcome: string; reported_at: string | null }
export type Destination = { id: string; account: string; version: number; available: boolean; verification_reference: string; reason: string }
export type Part = {
  id: string; source_id: number; amount_minor: string; state: string; destination_id: string; destination_version: number
  masked_destination: string; attempt: Attempt | null; reason: string; closed_at: string | null
}
export type RefundDetail = Refund & { parts: Part[] }
export type StaffRefundPart = Part & {
  destination: Destination; payer_reference: string; topup_id: string; transfer_reference: string
}
export type StaffRefundDetail = Refund & { customer_email: string; parts: StaffRefundPart[] }
export type Preview = Currency & {
  state: string; preview_id: string | null; amount_minor: string; unverified_minor: string; expires_at: string | null
  authorization_preview_id: string | null; authorization_expires_at: string | null
  parts: { source_id: number; amount_minor: string; masked_destination: string; version: number }[]
}
export type Source = { source_id: number; topup_id: string; transfer_reference: string; available_minor: string; held_minor: string; state: string; destination: Destination | null }
export type DestinationReview = Currency & {
  id: string; amount_minor: string; state: 'needs_review' | 'ready' | 'balance_changed' | 'destination_changed' | 'refund_requested'
  authorized: boolean; refund_id: string | null; created_at: string
}
export type StaffDestinationReview = DestinationReview & { customer_email: string }
export type StaffDestinationReviewDetail = StaffDestinationReview & { sources: Source[] }
export type Evidence = { id: string; state: 'pending' | 'ready' | 'rejected' | 'purged'; expires_at: string }
export type RefundAction = 'request' | 'consent' | 'start' | 'report' | 'match' | 'reject'

export function useMoneyRead<T>(path: string, locale: Locale, enabled = true, staleTime: 'static' | number = 0) {
  const { status, version } = useSession()
  const online = useConnection()
  const first = useStaffEntry(version)?.firstRead
  return useQuery<T>({
    ...(first?.path === path ? { initialData: first.data as T } : {}),
    queryKey: ['money', version, path], enabled: enabled && online && status === 'active',
    queryFn: ({ signal }) => sessionRequest<T>(path, locale, { signal }),
    gcTime: 0, staleTime: first?.path === path ? Infinity : staleTime, retry: false, refetchOnWindowFocus: true, refetchOnReconnect: 'always',
  })
}

export function useMoneyPage<T>(path: string, locale: Locale, page: number, enabled = true) {
  return useMoneyRead<Page<T>>(`${path}${path.includes('?') ? '&' : '?'}page=${page}`, locale, enabled)
}

export function moneyPost<T>(path: string, locale: Locale, body?: object, key?: string) {
  const options = jsonBody('POST', body)
  const headers = new Headers(options.headers)
  if (key) headers.set('Idempotency-Key', key)
  return path.startsWith('staff/')
    ? staffFinancialRequest<T>(path, locale, { ...options, headers })
    : sessionRequest<T>(path, locale, { ...options, headers })
}

export function isUncertain(error: unknown) {
  return !(error instanceof RequestError) || error.status >= 500 || (error.status >= 200 && error.status < 300)
}

export async function refundWrite(path: string, locale: Locale, action: RefundAction, body: object, key: string, resume = false) {
  const operation = () => sessionRequest<RefundDetail>(`refunds/operations/${key}/?action=${action}`, locale)
  if (resume) {
    try {
      return await operation()
    } catch (error) {
      if (!(error instanceof RequestError) || error.status !== 404) throw error
    }
  }
  try {
    return await moneyPost<RefundDetail | Part>(path, locale, body, key)
  } catch (error) {
    if (!isUncertain(error)) throw error
    try {
      return await operation()
    } catch {
      throw error
    }
  }
}

export function proofBlob(proof: Proof, id: string, locale: Locale) {
  const path = `topups/${id}/proof/`
  if (proof.download_url !== `/api/v1/${path}`) throw new Error('Invalid proof URL')
  return sessionBlob(path, locale, {
    headers: { 'X-File-Reference': proof.download_reference },
  }, 'image/png')
}

export function parseMoney(value: string, exponent: number) {
  const normalized = value.trim().replace(/[٠-٩۰-۹]/g, (digit) => String(digit.charCodeAt(0) & 15))
    .replace('٫', '.')
  if (!/^\d+(?:\.\d+)?$/.test(normalized)) return null
  const [whole, fraction = ''] = normalized.split('.')
  if (fraction.length > exponent || whole.length > 19) return null
  const minor = BigInt(whole + fraction.padEnd(exponent, '0'))
  return minor > 0n && minor <= 9223372036854775807n ? minor.toString() : null
}

export const referencePattern = '[A-Za-z0-9][A-Za-z0-9._/\\-]{0,119}'

type PendingRefund = { key: string; preview: string }
const refundRecoveryStorage = 'rentiva.pending-refund'

function refundRecoveryKey(owner: number, refundId?: string) {
  return `${refundRecoveryStorage}:${owner}:${refundId ?? 'new'}`
}

export function readRefundRecovery(owner: number, refundId?: string): PendingRefund | undefined {
  try {
    const stored = sessionStorage.getItem(refundRecoveryKey(owner, refundId))
    if (!stored) return
    const [key, preview] = stored.split('/')
    if ([key, preview].every((value) => /^[a-f0-9-]{36}$/.test(value ?? ''))) return { key, preview }
  } catch {
    // The form can still retry using its in-memory record.
  }
}

export function saveRefundRecovery(owner: number, refundId: string | undefined, pending?: PendingRefund) {
  try {
    if (pending) sessionStorage.setItem(refundRecoveryKey(owner, refundId), `${pending.key}/${pending.preview}`)
    else sessionStorage.removeItem(refundRecoveryKey(owner, refundId))
  } catch {
    // Storage may be disabled by the browser.
  }
}

export type { PendingRefund }
