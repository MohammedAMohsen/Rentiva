import { useState } from 'react'
import { LogOut } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { useFeedback } from '../useFeedback'
import { accountCopy } from './copy'
import { describeAccountError } from './forms'
import { logout } from './session'

export default function SignOutButton({ className, onSignedOut, to = '/login' }: { className: string; onSignedOut?: () => void; to?: string }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const [pending, setPending] = useState(false)
  const notify = useFeedback()
  const navigate = useNavigate()
  return <button className={className} type="button" disabled={pending} onClick={async () => {
    setPending(true)
    try {
      await logout(locale)
    } catch (error) {
      notify('error', describeAccountError(error, t).text)
      setPending(false)
      return
    }
    notify('success', t.signedOut)
    onSignedOut?.()
    void navigate(to, { replace: true })
  }}><LogOut size={18} aria-hidden="true" />{pending ? copy[locale].loading : t.logout}</button>
}
