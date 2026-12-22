import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { sessionRequest, useSession } from '../account/session'
import type { Locale } from '../copy'
import { useConnection } from '../requests'
import { useStaffEntry } from './entry'
import { readPortalStatus, verificationChanged } from './verification'

export function useStaffCapabilities(locale: Locale, enabled = true) {
  const { status, version } = useSession()
  const online = useConnection()
  // Fresh only for the prepared mount. StaffWorkspace clears the handoff after commit.
  const entry = useStaffEntry(version)
  return useQuery({
    queryKey: ['staff-capabilities', version],
    initialData: entry?.access, staleTime: entry ? Infinity : 0,
    enabled: enabled && status === 'active' && online,
    queryFn: ({ signal }) => sessionRequest<{ grants: string[] }>('staff/me/', locale, { signal }),
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: true,
    refetchOnReconnect: 'always',
  })
}

export function usePortalVerification(locale: Locale, enabled: boolean) {
  const { version } = useSession()
  const online = useConnection()
  const entry = useStaffEntry(version)
  const status = useQuery({
    queryKey: ['staff-verification', version],
    initialData: entry?.portal, staleTime: entry ? Infinity : 0,
    enabled: enabled && online,
    queryFn: ({ signal }) => readPortalStatus(locale, signal),
    retry: false,
    gcTime: 0,
    refetchInterval: query => query.state.data?.state === 'ready' ? 15_000 : false,
    refetchOnWindowFocus: true,
  })
  const { refetch } = status
  const expiresAt = status.data?.expires_at
  useEffect(() => {
    if (!enabled || !online) return
    const refresh = () => { void refetch() }
    window.addEventListener(verificationChanged, refresh)
    const timer = expiresAt ? window.setTimeout(refresh, Math.max(0, Date.parse(expiresAt) - Date.now())) : undefined
    return () => {
      window.removeEventListener(verificationChanged, refresh)
      window.clearTimeout(timer)
    }
  }, [enabled, expiresAt, online, refetch])
  return status
}
