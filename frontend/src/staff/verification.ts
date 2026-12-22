import { sessionRequest } from '../account/session'
import type { Locale } from '../copy'
import { jsonBody, RequestError } from '../requests'

export type PortalStatus = {
  state: 'disabled' | 'login_required' | 'enrollment_required' | 'locked' | 'ready'
  expires_at: string | null
  origin: string | null
}

export type ActionTarget = { path: string; method: 'POST' | 'PUT'; binding: string }
type Result = { state: 'enrolled' | 'ready'; expires_at: string | null; proof: string | null }
type Options = {
  challenge_id: string
  public_key: PublicKeyCredentialCreationOptionsJSON & PublicKeyCredentialRequestOptionsJSON
}
type Pending = { target: ActionTarget; finish: (proof?: string) => void }

export const verificationChanged = 'rentiva-staff-verification-changed'
const listeners = new Set<() => void>()
let pending: Pending | null = null

export function announceVerificationChange() {
  window.dispatchEvent(new Event(verificationChanged))
}

export function subscribeVerification(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

export function pendingStaffAction() {
  return pending
}

export function readPortalStatus(locale: Locale, signal?: AbortSignal) {
  return sessionRequest<PortalStatus>('staff/verification/', locale, { signal })
}

export async function performPasskey(
  locale: Locale, purpose: 'portal' | 'enroll' | 'action', signal: AbortSignal,
  extras?: { code: string } | { target: ActionTarget },
) {
  if (
    !isSecureContext || !window.PublicKeyCredential
    || !PublicKeyCredential.parseCreationOptionsFromJSON || !PublicKeyCredential.parseRequestOptionsFromJSON
  ) throw new RequestError(400, { code: 'staff_browser_unsupported' })

  const challenge = await sessionRequest<Options>('staff/verification/options/', locale, {
    ...jsonBody('POST', { ceremony: purpose, ...extras }), signal,
  })
  const publicKey = challenge.public_key
  const credential = purpose === 'enroll'
    ? await navigator.credentials.create({ publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(publicKey), signal })
    : await navigator.credentials.get({ publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(publicKey), signal })
  if (!(credential instanceof PublicKeyCredential)) throw new DOMException('Verification cancelled', 'NotAllowedError')
  const result = await sessionRequest<Result>('staff/verification/verify/', locale, {
    ...jsonBody('POST', { challenge_id: challenge.challenge_id, credential: credential.toJSON() }), signal,
  })
  announceVerificationChange()
  return result
}

export async function staffFinancialRequest<T>(path: string, locale: Locale, options: RequestInit) {
  try {
    return await sessionRequest<T>(path, locale, options)
  } catch (error) {
    if (!(error instanceof RequestError) || error.code !== 'staff_action_verification_required') throw error
  }
  if (pending || (options.method !== 'POST' && options.method !== 'PUT')) {
    throw new RequestError(403, { code: 'staff_action_cancelled' })
  }
  const headers = new Headers(options.headers)
  const input = new TextEncoder().encode((headers.get('Idempotency-Key') ?? '') + '\n' + (options.body ?? ''))
  const digest = await crypto.subtle.digest('SHA-256', input)
  const binding = Array.from(new Uint8Array(digest), octet => octet.toString(16).padStart(2, '0')).join('')
  if (pending) throw new RequestError(403, { code: 'staff_action_cancelled' })

  const target: ActionTarget = { path, method: options.method, binding }
  const proof = await new Promise<string | undefined>(resolve => {
    pending = {
      target,
      finish(value) {
        pending = null
        listeners.forEach(listener => listener())
        resolve(value)
      },
    }
    listeners.forEach(listener => listener())
  })
  if (!proof) throw new RequestError(403, { code: 'staff_action_cancelled' })
  headers.set('X-Staff-Action-Proof', proof)
  return sessionRequest<T>(path, locale, { ...options, headers })
}
