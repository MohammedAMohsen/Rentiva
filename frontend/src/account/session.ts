import { useSyncExternalStore } from 'react'
import type { Locale } from '../copy'
import { readLocale } from '../preferences'
import { apiFetch, apiRequest, csrfRequest, jsonBody, RequestError, withBrowserSession } from '../requests'

type Status = 'loading' | 'guest' | 'active' | 'unavailable'
type Access = { access: string }
const markerKey = 'rentiva.browser-session'
const noticeKey = 'rentiva.account-notice'
type AccountNotice = 'activated' | 'password' | 'email' | 'closed'
let marker = localStorage.getItem(markerKey)
let session = { status: (marker ? 'loading' : 'guest') as Status, version: 0 }
let controller = new AbortController()
let token: string | undefined
let restoration: { identity: AbortSignal; pending: Promise<void> } | undefined
const subscribers = new Set<() => void>()

function subscribe(listener: () => void) {
  subscribers.add(listener)
  return () => { subscribers.delete(listener) }
}

export function useSession() {
  return useSyncExternalStore(subscribe, () => session)
}

export function assertSessionVersion(version: number) {
  readMarker()
  if (session.version !== version) throw new DOMException('Session changed', 'AbortError')
}

function publish(status: Status, access?: string, identityChanged = false) {
  if (identityChanged) {
    controller.abort()
    controller = new AbortController()
  }
  token = access
  session = { status, version: session.version + Number(identityChanged) }
  subscribers.forEach((listener) => listener())
}

function writeMarker(value: string | null) {
  marker = value
  if (value) localStorage.setItem(markerKey, value)
  else localStorage.removeItem(markerKey)
}

function readMarker() {
  const current = localStorage.getItem(markerKey)
  if (current === marker) return
  marker = current
  publish(marker ? 'loading' : 'guest', undefined, true)
  if (marker) void restoreSession()
}

export function startSession() {
  window.addEventListener('storage', ({ key }) => {
    if (key === markerKey || key === null) readMarker()
  })
  window.addEventListener('pageshow', readMarker)
  if (marker) void restoreSession()
}

async function refreshCookie(locale: Locale, signal: AbortSignal) {
  // Renewal runs under the browser session lock. The same-origin CSRF cookie
  // can be echoed directly when it is present; Django still validates it.
  const csrfCookie = import.meta.env.VITE_RENTIVA_CSRF_COOKIE ?? 'csrftoken'
  const prefix = `${csrfCookie}=`
  const csrfToken = document.cookie.split(';').map((value) => value.trim())
    .find((value) => value.startsWith(prefix))?.slice(prefix.length)
  if (csrfToken && /^[a-zA-Z0-9]{32}$/.test(csrfToken)) {
    try {
      return await apiRequest<Access>('auth/jwt/refresh/', locale, {
        method: 'POST', signal, headers: { 'X-CSRFToken': csrfToken },
      })
    } catch (error) {
      if (!(error instanceof RequestError) || error.status !== 403) throw error
    }
  }
  return csrfRequest<Access>('auth/jwt/refresh/', locale, { method: 'POST', signal })
}

function refreshRejected(error: unknown) {
  return error instanceof RequestError && error.status === 401
}

export function restoreSession() {
  const identity = controller.signal
  if (session.status === 'active' || !marker) return Promise.resolve()
  if (restoration?.identity === identity) return restoration.pending
  publish('loading')
  const pending = withBrowserSession(async () => {
    readMarker()
    if (identity.aborted) return
    try {
      const { access } = await refreshCookie(readLocale(), identity)
      if (identity.aborted) return
      if (localStorage.getItem(markerKey) !== marker) readMarker()
      else publish('active', access)
    } catch (error) {
      if (identity.aborted) return
      if (localStorage.getItem(markerKey) !== marker) {
        readMarker()
      } else if (refreshRejected(error)) {
        writeMarker(null)
        publish('guest', undefined, true)
      } else {
        publish('unavailable')
      }
    }
  })
  restoration = { identity, pending }
  void pending.finally(() => { if (restoration?.pending === pending) restoration = undefined })
  return pending
}

export function endLocalSession() {
  if (localStorage.getItem(markerKey) !== marker) {
    readMarker()
    return
  }
  writeMarker(null)
  publish('guest', undefined, true)
}

export function readAccountNotice() {
  return sessionStorage.getItem(noticeKey)
}

export function clearAccountNotice() {
  sessionStorage.removeItem(noticeKey)
}

export function finishAccountAction(notice: AccountNotice, loginSearch?: URLSearchParams) {
  sessionStorage.setItem(noticeKey, notice)
  window.location.replace(loginSearch ? `/login?${loginSearch}` : '/login')
}

export function login(email: string, password: string, locale: Locale) {
  return startBrowserLogin('auth/jwt/create/', { email, password }, locale)
}

export function loginWithGoogle(credential: string, locale: Locale) {
  return startBrowserLogin('google/', { token: credential }, locale)
}

function startBrowserLogin(path: string, body: object, locale: Locale) {
  const identity = controller.signal
  return withBrowserSession(async () => {
    readMarker()
    identity.throwIfAborted()
    const { access } = await csrfRequest<Access>(path, locale, {
      ...jsonBody('POST', body), signal: identity,
    })
    identity.throwIfAborted()
    writeMarker(crypto.randomUUID())
    publish('active', access, true)
  })
}

export function register(fields: object, locale: Locale) {
  const identity = controller.signal
  return withBrowserSession(() => {
    readMarker()
    identity.throwIfAborted()
    return csrfRequest('auth/users/', locale, { ...jsonBody('POST', fields), signal: identity })
  })
}

async function renew(previous: string, locale: Locale, identity: AbortSignal) {
  return withBrowserSession(async () => {
    identity.throwIfAborted()
    if (localStorage.getItem(markerKey) !== marker) {
      readMarker()
      identity.throwIfAborted()
    }
    if (token !== previous) return
    try {
      const { access } = await refreshCookie(locale, identity)
      identity.throwIfAborted()
      token = access
    } catch (error) {
      if (!identity.aborted && refreshRejected(error)) endLocalSession()
      throw error
    }
  })
}

export async function recheckSession(locale: Locale) {
  if (!token) return
  const identity = controller.signal
  try {
    await renew(token, locale, identity)
  } catch {
    if (!identity.aborted) publish('unavailable', undefined, true)
  }
}

export async function logout(locale: Locale) {
  const identity = controller.signal
  const markerAtStart = marker
  const send = () => withBrowserSession(async () => {
    identity.throwIfAborted()
    if (localStorage.getItem(markerKey) !== markerAtStart) {
      readMarker()
      identity.throwIfAborted()
    }
    const headers = { Authorization: `Bearer ${token}` }
    await csrfRequest('auth/users/logout/', locale, { method: 'POST', headers, signal: identity })
    if (!identity.aborted) endLocalSession()
  })
  const previous = token
  if (!previous) return
  try {
    await send()
  } catch (error) {
    if (!refreshRejected(error)) throw error
    await renew(previous, locale, identity)
    await send()
  }
}

type AccessMode = 'required' | 'optional'
type BoundRequest<T> = (options: RequestInit) => Promise<T>

async function requestForIdentity<T>(request: BoundRequest<T>, locale: Locale, options?: RequestInit, mode: AccessMode = 'required') {
  readMarker()
  const previous = token
  const identity = controller.signal
  if (session.status !== 'active' && (mode === 'required' || session.status !== 'guest')) throw new RequestError(401)
  const signal = options?.signal ? AbortSignal.any([options.signal, identity]) : identity
  const send = async (access?: string) => {
    signal.throwIfAborted()
    const headers = new Headers(options?.headers)
    if (access) headers.set('Authorization', `Bearer ${access}`)
    const result = await request({ ...options, headers, signal })
    readMarker()
    signal.throwIfAborted()
    return result
  }
  try {
    return await send(previous)
  } catch (error) {
    if (!previous || !refreshRejected(error) || signal.aborted) throw error
    await renew(previous, locale, identity)
    return send(token)
  }
}

export function sessionRequest<T>(path: string, locale: Locale, options?: RequestInit, mode?: AccessMode) {
  return requestForIdentity((init) => apiRequest<T>(path, locale, init), locale, options, mode)
}

export function sessionWrite<T>(path: string, locale: Locale, options: RequestInit) {
  return requestForIdentity(async (init) => {
    if (new Headers(init.headers).has('Authorization')) return apiRequest<T>(path, locale, init)

    const write = () => {
      readMarker()
      init.signal?.throwIfAborted()
      return csrfRequest<T>(path, locale, init)
    }
    if (!path.startsWith('assistant/')) return withBrowserSession(write)

    // An assistant provider can take several seconds to answer. Its guest
    // cookie is independent. Retry only a CSRF rejection before any effect.
    const assistantWrite = async () => {
      try {
        return await write()
      } catch (error) {
        if (!(error instanceof RequestError) || error.code !== 'csrf_failed') throw error
        return write()
      }
    }
    return navigator.locks ? navigator.locks.request('rentiva-assistant-write', assistantWrite) : assistantWrite()
  }, locale, options, 'optional')
}

export function sessionBlob(path: string, locale: Locale, options: RequestInit, contentType = 'image/webp') {
  return requestForIdentity(async (init) => {
    const response = await apiFetch(path, locale, init)
    if (!response.ok) throw new RequestError(response.status)
    if (response.headers.get('Content-Type') !== contentType) throw new Error('Unexpected image response')
    return response.blob()
  }, locale, options)
}
