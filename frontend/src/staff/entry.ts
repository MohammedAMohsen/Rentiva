import { createContext, useContext } from 'react'
import type { ComponentType } from 'react'
import { useLocation } from 'react-router-dom'
import { assertSessionVersion, sessionRequest } from '../account/session'
import type { Locale } from '../copy'
import { RequestError } from '../requests'
import { readPortalStatus } from './verification'
import type { PortalStatus } from './verification'
import type { Appointment } from './Operations'
import type { Page } from '../catalog/api'
import type { Topup, TopupInstructions } from '../wallet/api'

export type StaffEntry = {
  version: number
  destination: string
  Portal: ComponentType
  Landing?: ComponentType
  access: { grants: string[] }
  portal: PortalStatus
  firstRead?: { path: string; data: Page<Appointment> | Page<Topup> | TopupInstructions }
}

// One render handoff, scoped to the session. Never put financial data in history or storage.
export const StaffEntryContext = createContext<{
  entry?: StaffEntry
  setEntry: (entry?: StaffEntry) => void
}>({ setEntry: () => {} })

export function useStaffEntry(version: number) {
  const { entry } = useContext(StaffEntryContext)
  const { pathname } = useLocation()
  return entry?.version === version && entry.destination === pathname ? entry : undefined
}

export function checkEntry(entry: StaffEntry, signal: AbortSignal) {
  signal.throwIfAborted()
  assertSessionVersion(entry.version)
  if (!navigator.onLine) throw new TypeError('Offline')
  const { state, expires_at, origin } = entry.portal
  if (state === 'disabled') return
  if (state === 'login_required') throw new RequestError(401)
  if (state !== 'ready' || !expires_at || !(Date.parse(expires_at) > Date.now())) {
    throw new RequestError(403, { code: 'staff_verification_required' })
  }
  if (origin !== location.origin) throw new RequestError(403, { code: 'staff_origin_required' })
}

export async function prepareStaffEntry(locale: Locale, version: number, signal: AbortSignal) {
  const [access, portal, { default: Portal }] = await Promise.all([
    sessionRequest<StaffEntry['access']>('staff/me/', locale, { signal }),
    readPortalStatus(locale, signal),
    import('./StaffPortal'),
  ])
  if (!Array.isArray(access?.grants) || !access.grants.length) throw new RequestError(403)
  const entry: StaffEntry = { version, access, portal, Portal, destination: '/staff' }
  checkEntry(entry, signal)
  if (access.grants.includes('operations')) {
    const path = 'staff/today/?page=1'
    const [data, { default: Landing }] = await Promise.all([
      sessionRequest<Page<Appointment>>(path, locale, { signal }), import('./Operations'),
    ])
    if (!Array.isArray(data?.results)) throw new RequestError(502)
    entry.Landing = Landing
    entry.firstRead = { path, data }
    entry.destination = '/staff/today'
  } else if (access.grants.includes('finance')) {
    const path = 'staff/topups/?page=1'
    const [data, { default: Landing }] = await Promise.all([
      sessionRequest<Page<Topup>>(path, locale, { signal }), import('../wallet/FinancePage'),
    ])
    if (!Array.isArray(data?.results)) throw new RequestError(502)
    entry.Landing = Landing
    entry.firstRead = { path, data }
    entry.destination = '/staff/finance'
  } else if (access.grants.includes('settings.manage')) {
    const path = 'staff/topup-channel/'
    const [data, { default: Landing }] = await Promise.all([
      sessionRequest<TopupInstructions>(path, locale, { signal }), import('../wallet/TopupChannelPage'),
    ])
    if (!data || data.channel === undefined) throw new RequestError(502)
    entry.Landing = Landing
    entry.firstRead = { path, data }
    entry.destination = '/staff/topup-channel'
  }
  checkEntry(entry, signal)
  return entry
}
