import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { isPrototype } from '../catalog/api'
import type { Locale } from '../copy'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import { apiRequest, RequestError } from '../requests'
import { useFeedback } from '../useFeedback'
import { accountCopy } from './copy'
import { loginWithGoogle } from './session'

type GoogleIdentity = {
  initialize: (options: {
    client_id: string; use_fedcm_for_button: boolean
    callback: (response: { credential?: string }) => void
  }) => void
  renderButton: (target: HTMLElement, options: {
    theme: 'outline' | 'outline_dark'; text: 'signin_with' | 'signup_with'
    shape: 'rectangular'; size: 'large'; width: number; locale: string; logo_alignment: 'center'
  }) => void
}

declare global {
  interface Window { google?: { accounts: { id?: GoogleIdentity } } }
}

let sdk: { locale: Locale; ready: Promise<GoogleIdentity> } | undefined

function loadGoogle(locale: Locale) {
  if (sdk?.locale === locale) return sdk.ready

  const previous = sdk
  const ready = (async () => {
    if (previous) {
      await previous.ready.catch(() => undefined)
      // GSI keeps the existing identity API if its script is loaded again.
      delete window.google?.accounts.id
    }
    return new Promise<GoogleIdentity>((resolve, reject) => {
      const script = document.createElement('script')
      script.src = `https://accounts.google.com/gsi/client?hl=${locale}`
      script.async = true
      const timer = window.setTimeout(fail, 10000)
      function cleanup() {
        window.clearTimeout(timer)
        script.remove()
      }
      function fail() {
        cleanup()
        reject(new Error('Google Identity Services unavailable'))
      }
      script.onload = () => {
        const identity = window.google?.accounts.id
        if (!identity) {
          fail()
          return
        }
        cleanup()
        resolve(identity)
      }
      script.onerror = fail
      document.head.append(script)
    })
  })()

  sdk = { locale, ready }
  void ready.catch(() => {
    if (sdk?.ready === ready) sdk = undefined
  })
  return ready
}

function GoogleButton({ clientId, signup }: { clientId: string; signup: boolean }) {
  const { locale, theme } = usePreferences()
  const t = accountCopy[locale]
  const notify = useFeedback()
  const root = useRef<HTMLDivElement>(null)
  const submitting = useRef(false)
  const [attempt, setAttempt] = useState(0)
  const [error, setError] = useState<'service' | 'signIn' | 'email'>()
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const container = root.current
    if (!container) return
    let active = true
    let observer: ResizeObserver | undefined
    let renderButton: (() => void) | undefined
    const systemTheme = window.matchMedia('(prefers-color-scheme: dark)')
    void loadGoogle(locale).then((identity) => {
      if (!active) return
      identity.initialize({
        client_id: clientId,
        use_fedcm_for_button: true,
        callback: async ({ credential }) => {
          if (!active || !credential || submitting.current) return
          submitting.current = true
          setBusy(true)
          setError(undefined)
          try {
            await loginWithGoogle(credential, locale)
            notify('success', t.signedIn)
          } catch (reason) {
            if (active) setError(reason instanceof RequestError && reason.code === 'google_email_not_authoritative' ? 'email' : 'signIn')
          } finally {
            submitting.current = false
            setBusy(false)
          }
        },
      })
      let rendered = ''
      renderButton = () => {
        const width = Math.min(400, Math.floor(container.clientWidth))
        const dark = theme === 'dark' || (theme === 'system' && systemTheme.matches)
        const buttonTheme = dark ? 'outline_dark' : 'outline'
        const layout = `${width}:${buttonTheme}`
        if (width < 100 || rendered === layout) return
        rendered = layout
        container.dataset.googleTheme = buttonTheme
        container.replaceChildren()
        identity.renderButton(container, {
          theme: buttonTheme, text: signup ? 'signup_with' : 'signin_with',
          shape: 'rectangular', size: 'large', width, locale, logo_alignment: 'center',
        })
      }
      observer = new ResizeObserver(renderButton)
      renderButton()
      observer.observe(container)
      if (theme === 'system') systemTheme.addEventListener('change', renderButton)
    }).catch(() => { if (active) setError('service') })
    return () => {
      active = false
      observer?.disconnect()
      if (renderButton) systemTheme.removeEventListener('change', renderButton)
      container.replaceChildren()
    }
  }, [attempt, clientId, locale, notify, signup, t.signedIn, theme])

  return <div className="google-auth">
    <div className="google-auth-divider"><span>{t.or}</span></div>
    <div className="google-auth-button" inert={busy}>
      <div ref={root} className="google-auth-control" />
    </div>
    {busy && <StatusMessage tone="pending">{t.googleConnecting}</StatusMessage>}
    {error && <StatusMessage tone="error">{error === 'email' ? t.googleUseEmail : error === 'service' ? t.googleUnavailable : t.googleFailed}</StatusMessage>}
    {error === 'service' && <button className="account-plain-button" type="button" onClick={() => {
      setError(undefined)
      setAttempt(attempt + 1)
    }}>{t.retry}</button>}
  </div>
}

export default function GoogleSignIn({ signup }: { signup: boolean }) {
  const { locale } = usePreferences()
  const configuration = useQuery({
    queryKey: ['google-sign-in-config'],
    enabled: !isPrototype,
    staleTime: 5 * 60 * 1000,
    queryFn: ({ signal }) => apiRequest<{ client_id: string | null }>('google/config/', locale, { signal }),
  })
  return configuration.data?.client_id ? <GoogleButton clientId={configuration.data.client_id} signup={signup} /> : null
}
