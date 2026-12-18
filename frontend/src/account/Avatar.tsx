import { useEffect, useRef, useState } from 'react'
import { Camera, UserRound } from 'lucide-react'
import { usePreferences } from '../preferences'
import { RequestError } from '../requests'
import { StatusMessage } from '../feedback'
import type { Avatar } from './api'
import { usePrivatePhoto, useProfileEdit } from './api'
import { accountCopy } from './copy'
import { sessionRequest } from './session'
import BlobImage from './BlobImage'

type Work = { id: string; state: 'pending' | 'ready' | 'rejected' | 'purged' }
const supported = ['image/jpeg', 'image/png', 'image/webp']

export default function ProfileAvatar({ avatar }: { avatar: Avatar | null }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const photo = usePrivatePhoto(avatar, locale)
  const update = useProfileEdit(locale)
  const input = useRef<HTMLInputElement>(null)
  const operation = useRef<AbortController | null>(null)
  const [file, setFile] = useState<File>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<keyof typeof t>()
  const [message, setMessage] = useState<keyof typeof t>()
  useEffect(() => () => operation.current?.abort(), [])

  function choose(selected?: File) {
    if (!selected) return
    setMessage(undefined)
    if (!supported.includes(selected.type) || selected.size > 10 * 1024 * 1024 || !selected.size) {
      setError('photoInvalid')
      return
    }
    setError(undefined)
    setFile(selected)
  }

  async function save() {
    if (!file || busy) return
    const active = new AbortController()
    operation.current = active
    const { signal } = active
    setBusy(true)
    setError(undefined)
    setMessage(undefined)
    try {
      const body = new FormData()
      body.set('purpose', 'avatar')
      body.set('file', file)
      let work = await sessionRequest<Work>('files/', locale, { method: 'POST', body, signal })
      for (let attempt = 0; work.state === 'pending' && attempt < 24; attempt += 1) {
        await new Promise((resolve) => setTimeout(resolve, 1250))
        work = await sessionRequest<Work>(`files/${work.id}/`, locale, { signal })
      }
      if (work.state !== 'ready') {
        if (work.state !== 'pending') setFile(undefined)
        setError(work.state === 'pending' ? 'photoSlow' : 'photoRejected')
        return
      }
      signal.throwIfAborted()
      await update.mutateAsync({ avatar_file: work.id })
      setFile(undefined)
      setMessage('photoSaved')
    } catch (reason) {
      if (!signal.aborted) {
        setFile(undefined)
        setError(reason instanceof RequestError && [400, 413, 422].includes(reason.status) ? 'photoRejected' : 'failed')
      }
    } finally {
      if (!signal.aborted) setBusy(false)
    }
  }

  async function remove() {
    setError(undefined)
    setMessage(undefined)
    try {
      await update.mutateAsync({ avatar_file: null })
      setMessage('photoRemoved')
    } catch {
      setError('failed')
    }
  }

  const locked = busy || update.isPending
  const placeholder = <UserRound size={35} strokeWidth={1.45} aria-hidden="true" />
  return <div className="profile-photo-row">
    <div className="profile-avatar">
      {file ? <BlobImage blob={file} alt={t.previewPhoto} onError={() => { setFile(undefined); setError('photoRejected') }} />
        : photo.data ? <BlobImage blob={photo.data} alt={t.profilePhoto} fallback={placeholder} />
          : placeholder}
    </div>
    <div className="profile-photo-controls">
      <h3>{t.photo}</h3>
      <p className="muted">{t.photoHint}</p>
      <input type="file" ref={input} accept="image/jpeg,image/png,image/webp" hidden onChange={(event) => {
        choose(event.target.files?.[0])
        event.target.value = ''
      }} />
      <div className="profile-photo-actions">
        <button type="button" className="button button-secondary" disabled={locked} onClick={() => input.current?.click()}>
          <Camera size={17} aria-hidden="true" />{avatar ? t.changePhoto : t.choosePhoto}
        </button>
        {file && <button type="button" className="button button-primary" disabled={locked} onClick={() => { void save() }}>{t.savePhoto}</button>}
        {file ? <button type="button" className="account-plain-button" disabled={locked} onClick={() => { setFile(undefined); setError(undefined) }}>{t.cancel}</button>
          : avatar && <button type="button" className="account-plain-button" disabled={locked} onClick={() => { void remove() }}>{t.removePhoto}</button>}
      </div>
      {error && <StatusMessage tone="error">{t[error]}</StatusMessage>}
      {busy ? <StatusMessage tone="pending">{t.photoProcessing}</StatusMessage>
        : message ? <StatusMessage tone="success">{t[message]}</StatusMessage>
          : photo.isError && <StatusMessage tone="error">{t.photoUnavailable}</StatusMessage>}
    </div>
  </div>
}
