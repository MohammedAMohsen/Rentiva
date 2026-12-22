import type { Locale } from './copy'
import { useSyncExternalStore } from 'react'

function subscribeConnection(listener: () => void) {
  window.addEventListener('online', listener)
  window.addEventListener('offline', listener)
  return () => {
    window.removeEventListener('online', listener)
    window.removeEventListener('offline', listener)
  }
}

export function useConnection() {
  return useSyncExternalStore(subscribeConnection, () => navigator.onLine)
}

export class RequestError extends Error {
  constructor(readonly status: number, readonly body?: unknown) {
    super(`API response: ${status}`)
  }

  get code() {
    return this.body && typeof this.body === 'object' && 'code' in this.body ? this.body.code : undefined
  }
}

export function apiFetch(path: string, locale: Locale, options?: RequestInit) {
  const headers = new Headers(options?.headers)
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')
  headers.set('Accept-Language', locale)
  return fetch(`/api/v1/${path}`, { ...options, headers, credentials: 'same-origin', cache: 'no-store', redirect: 'error' })
}

export async function apiRequest<T>(path: string, locale: Locale, options?: RequestInit): Promise<T> {
  const response = await apiFetch(path, locale, options)
  if (response.status === 204 || response.status === 205) return undefined as T
  const body: unknown = await response.json().catch(() => undefined)
  if (!response.ok || body === undefined) throw new RequestError(response.status, body)
  return body as T
}

export function jsonBody(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', body?: object): RequestInit {
  return body === undefined ? { method } : {
    method, body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' },
  }
}

// Login can rotate CSRF and renewal rotates the cookie. Keep the bootstrap
// and its write together across tabs, including guest writes during sign-in.
let browserQueue: Promise<unknown> = Promise.resolve()

export function withBrowserSession<T>(operation: () => Promise<T>) {
  if (navigator.locks) return navigator.locks.request('rentiva-browser-session', operation)
  const result = browserQueue.then(operation)
  browserQueue = result.catch(() => undefined)
  return result
}

export async function csrfRequest<T>(path: string, locale: Locale, options: RequestInit) {
  const bootstrap = () => apiRequest<{ csrfToken: string }>('auth/csrf/', locale, { signal: options.signal })
  const { csrfToken } = await (navigator.locks ? navigator.locks.request('rentiva-csrf', bootstrap) : bootstrap())
  const headers = new Headers(options.headers)
  headers.set('X-CSRFToken', csrfToken)
  return apiRequest<T>(path, locale, { ...options, headers })
}
