import { skipToken, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Locale } from '../copy'
import type { Theme } from '../preferences'
import { jsonBody, RequestError, useConnection } from '../requests'
import { assertSessionVersion, sessionBlob, sessionRequest, useSession } from './session'

export type Identity = {
  id: number; first_name: string; last_name: string; full_name: string; email: string
  has_usable_password: boolean
}

export type Avatar = { file_id: string; download_url: string; download_reference: string; expires_at: string }
export type Profile = {
  phone: string; organization_name: string; preferred_language: Locale | ''; theme: Theme; avatar: Avatar | null
}

export type ProfileEdit = Partial<Omit<Profile, 'avatar'>> & { avatar_file?: string | null }

export function useIdentityDetails(locale: Locale) {
  const { status, version } = useSession()
  const online = useConnection()
  return useQuery({
    queryKey: ['account-identity', version], enabled: status === 'active' && online, refetchOnReconnect: 'always',
    refetchOnWindowFocus: true,
    queryFn: ({ signal }) => sessionRequest<Identity>('auth/users/me/', locale, { signal }),
    staleTime: 30_000,
  })
}

export function useProfile(locale: Locale) {
  const { status, version } = useSession()
  const online = useConnection()
  return useQuery({
    queryKey: ['account-profile', version], enabled: status === 'active' && online, refetchOnReconnect: 'always',
    refetchOnWindowFocus: true,
    queryFn: ({ signal }) => sessionRequest<Profile>('profile/me/', locale, { signal }),
    staleTime: 30_000,
  })
}

export function usePrivatePhoto(avatar: Avatar | null, locale: Locale) {
  const { status, version } = useSession()
  return useQuery({
    queryKey: ['account-avatar', version, avatar?.file_id],
    queryFn: status === 'active' && avatar ? ({ signal }) => {
      assertSessionVersion(version)
      return downloadPhoto(avatar, locale, signal)
    } : skipToken,
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  })
}

async function downloadPhoto(avatar: Avatar, locale: Locale, signal: AbortSignal) {
  function download(ref: Avatar) {
    const path = `/api/v1/files/${ref.file_id}/download/`
    if (ref.download_url !== path) throw new Error('Invalid avatar download path')
    return sessionBlob(path.slice('/api/v1/'.length), locale, {
      signal, headers: { 'X-File-Reference': ref.download_reference },
    })
  }

  if (Date.parse(avatar.expires_at) > Date.now()) {
    try {
      return await download(avatar)
    } catch (error) {
      if (!(error instanceof RequestError) || error.status !== 404) throw error
    }
  }
  const profile = await sessionRequest<Profile>('profile/me/', locale, { signal })
  if (profile.avatar?.file_id !== avatar.file_id) throw new Error('Avatar has changed')
  return download(profile.avatar)
}

export function useProfileEdit(locale: Locale) {
  const { version } = useSession()
  const client = useQueryClient()
  const queryKey = ['account-profile', version]
  return useMutation({
    scope: { id: `account-profile-${version}` }, gcTime: 0, networkMode: 'always',
    async mutationFn(fields: ProfileEdit) {
      await client.cancelQueries({ queryKey })
      assertSessionVersion(version)
      return sessionRequest<Profile>('profile/me/', locale, jsonBody('PATCH', fields))
    },
    onSuccess(profile) {
      client.setQueriesData({ queryKey, exact: true }, profile)
    },
    onError() {
      void client.invalidateQueries({ queryKey })
    },
  })
}
