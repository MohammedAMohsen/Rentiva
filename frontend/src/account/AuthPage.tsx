import { useEffect, useId, useRef, useState } from 'react'
import { KeyRound, LockKeyhole, Mail, ShoppingBag } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, Navigate, useLocation, useParams } from 'react-router-dom'
import { FetchState } from '../catalog/ui'
import PageMeta from '../PageMeta'
import { usePreferences } from '../preferences'
import { apiRequest, jsonBody, RequestError } from '../requests'
import { StatusMessage } from '../feedback'
import { useFeedback } from '../useFeedback'
import { useCart } from '../rental/api'
import { accountCopy } from './copy'
import AuthArtwork from './AuthArtwork'
import GoogleSignIn from './GoogleSignIn'
import { EmailField, AccountField, PasswordField, SubmitButton, FormError, describeAccountError, fields, useAccountForm } from './forms'
import {
  clearAccountNotice, finishAccountAction, login, recheckSession, register, restoreSession, readAccountNotice, useSession,
} from './session'

type AuthMode = 'login' | 'register' | 'forgot-password' | 'resend-activation' | 'activate' | 'reset-password' | 'confirm-email'
const startingScenes: Record<AuthMode, number> = {
  login: 0, register: 1, 'forgot-password': 2, 'reset-password': 2, 'resend-activation': 3, activate: 3, 'confirm-email': 3,
}

type AssistantDestination = { path: string; floating: boolean }
const activationEntryKey = 'rentiva.assistantActivationEntry'

function assistantDestination(params: URLSearchParams): AssistantDestination | undefined {
  if (params.get('next') !== 'assistant') return
  const entry = params.get('entry') ?? ''
  const validEntry = /^\/(?:assistant|equipment(?:\/[\w-]+)?|packages(?:\/[\w-]+)?|cart|compare|pickup|info(?:\/[\w-]+)?|guides\/[\w-]+|account(?:\/security)?|rental-policy)?(?:\?[^#\\\p{Cc}]*)?$/u.test(entry)
  return {
    path: validEntry ? entry : '/assistant',
    floating: validEntry && params.get('floating') === '1',
  }
}

function assistantSearch(entry: AssistantDestination) {
  return new URLSearchParams({ next: 'assistant', entry: entry.path, floating: entry.floating ? '1' : '0' })
}

function rememberActivationEntry(suffix: string) {
  const entry = assistantDestination(new URLSearchParams(suffix))
  if (!entry) {
    localStorage.removeItem(activationEntryKey)
    return
  }
  // Only the public route and display mode are needed in the activation tab.
  const search = assistantSearch({ ...entry, path: entry.path.split('?')[0] })
  search.set('expires', String(Date.now() + 60 * 60 * 1000))
  localStorage.setItem(activationEntryKey, search.toString())
}

function consumeActivationEntry() {
  const search = new URLSearchParams(localStorage.getItem(activationEntryKey) ?? '')
  localStorage.removeItem(activationEntryKey)
  const entry = assistantDestination(search)
  if (entry && Number(search.get('expires')) > Date.now()) return assistantSearch(entry)
}

function ResumeAfterSignIn({ cart, assistant, destination }: {
  cart: boolean; assistant?: AssistantDestination; destination?: string
}) {
  const { locale } = usePreferences()
  const read = useCart()
  if (assistant) return <Navigate to={assistant.path} state={assistant.floating ? { openAssistant: true } : null} replace />
  if (destination) return <Navigate to={destination} replace />
  if (cart) return <Navigate to="/cart" replace />
  if (!read.online || read.isError) return <FetchState
    error={read.error ?? new Error(accountCopy[locale].failed)}
    retry={read.online ? () => { void read.refetch() } : undefined} />
  if (read.isPending) return <FetchState />
  return <Navigate to={read.data?.lines.length || read.data?.merge_count ? '/cart' : '/account'} replace />
}

function Result({ title, message, to, label }: { title: string; message: string; to: string; label: string }) {
  const heading = useRef<HTMLHeadingElement>(null)
  const messageId = useId()
  useEffect(() => { heading.current?.focus() }, [])
  return <>
    <span className="account-emblem"><Mail size={24} aria-hidden="true" /></span>
    <h1 ref={heading} tabIndex={-1} aria-describedby={messageId}>{title}</h1>
    <div className="auth-mail-result" id={messageId}><StatusMessage tone="pending" announce={false}>{message}</StatusMessage></div>
    <Link className="button button-secondary account-submit" to={to}>{label}</Link>
  </>
}

function MailResult({ message, suffix }: { message: string; suffix: string }) {
  const t = accountCopy[usePreferences().locale]
  return <Result title={import.meta.env.VITE_RENTIVA_LOCAL_MAIL ? t.localMailTitle : t.checkInbox}
    message={import.meta.env.VITE_RENTIVA_LOCAL_MAIL ? t.localMailNotice : message}
    to={`/login${suffix}`} label={t.login} />
}

export default function AuthPage({ mode }: { mode: AuthMode }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const location = useLocation()
  const params = new URLSearchParams(location.search)
  const cart = params.get('next') === 'cart'
  const assistant = assistantDestination(params)
  const next = params.get('next')
  const bookingPath = /^\/(?:cart\/checkout|checkout\/[a-f\d-]{36}|account\/(?:overview|quotes|bookings(?:\/[a-f\d-]{36}(?:\/(?:amend|cancel))?)?))$/i
  const destination = next === 'wallet' ? '/account/wallet' : next && bookingPath.test(next) ? next : undefined
  const suffix = assistant ? '?' + assistantSearch(assistant) : cart ? '?next=cart' : destination ? `?next=${encodeURIComponent(next ?? '')}` : ''
  const [notice] = useState(() => mode === 'login' ? readAccountNotice() : null)
  useEffect(() => { if (notice) clearAccountNotice() }, [notice])
  const { status } = useSession()
  const basic = mode === 'login' || mode === 'register'
  const noticeText = notice === 'activated' ? t.activated
    : notice === 'password' ? t.resetDone : notice === 'email' ? t.emailChanged : notice === 'closed' ? t.accountClosed : undefined
  const title = {
    login: t.login, register: t.register, 'forgot-password': t.recover, 'resend-activation': t.resend,
    activate: t.activation, 'reset-password': t.recover, 'confirm-email': t.confirmEmail,
  }[mode]
  return <div className="wrap auth-wrap">
    <PageMeta title={title} noIndex />
    <div className="auth-layout">
      <AuthArtwork startingScene={startingScenes[mode]} />
      <section className="auth-section" aria-label={title}>
        <div className="auth-card">
          {basic && (status === 'loading' || status === 'unavailable') ? <FetchState
            error={status === 'unavailable' ? new Error(t.failed) : undefined} retry={() => { void restoreSession() }} />
            : basic && status === 'active' && (assistant || !noticeText) ? <ResumeAfterSignIn cart={cart} assistant={assistant} destination={destination} />
              : basic ? <Credentials signup={mode === 'register'} cart={cart} suffix={suffix} notice={noticeText}
                required={location.state?.fromAccount === true} />
                : mode === 'forgot-password' || mode === 'resend-activation'
                  ? <EmailRequest resend={mode === 'resend-activation'} suffix={suffix} />
                  : mode === 'reset-password' ? <ResetPassword /> : <EmailLinkAction mode={mode} />}
        </div>
      </section>
    </div>
  </div>
}

function Credentials({ signup, cart, suffix, notice, required }: {
  signup: boolean; cart: boolean; suffix: string; notice?: string; required?: boolean
}) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const client = useQueryClient()
  const notify = useFeedback()
  const [inactive, setInactive] = useState(false)
  const form = useAccountForm(signup ? 'invalid' : 'credentials')
  const { version } = useSession()
  if (signup && form.done) return <MailResult message={t.signupSent} suffix={suffix} />

  return <>
    <span className="account-emblem">{signup ? <ShoppingBag size={24} aria-hidden="true" /> : <LockKeyhole size={24} aria-hidden="true" />}</span>
    <h1>{signup ? t.register : t.login}</h1>
    <p className="auth-intro">{signup ? t.registerIntro : t.loginIntro}</p>
    {cart && <p className="account-message"><ShoppingBag size={17} aria-hidden="true" />{t.returnCart}</p>}
    {required && <p className="account-message">{t.requiredLogin}</p>}
    {notice && <StatusMessage tone="success">{notice}</StatusMessage>}
    {signup && import.meta.env.VITE_RENTIVA_LOCAL_MAIL && <p className="account-message">{t.localMailNotice}</p>}
    <form className="account-form" onSubmit={(event) => form.submit(event, async (data) => {
      setInactive(false)
      const email = String(data.get('email')).trim()
      const password = String(data.get('password'))
      if (signup) {
        const values = fields(data, 'first_name', 'last_name', 're_password')
        if (password !== values.re_password) throw new RequestError(400, { re_password: true })
        await register({ ...values, email, password }, locale)
        rememberActivationEntry(suffix)
        void client.invalidateQueries({ queryKey: ['rental-cart', version] })
      } else {
        try {
          await login(email, password, locale)
          notify('success', t.signedIn)
        } catch (error) {
          setInactive(error instanceof RequestError && error.code === 'account_inactive')
          throw error
        }
      }
    })}>
      {signup && <div className="account-fields-pair">
        <AccountField label={t.firstName} name="first_name" autoComplete="given-name" dir="auto" required minLength={2} maxLength={150} error={form.error} />
        <AccountField label={t.lastName} name="last_name" autoComplete="family-name" dir="auto" required minLength={2} maxLength={150} error={form.error} />
      </div>}
      <EmailField label={t.email} autoComplete={signup ? 'email' : 'username'} error={form.error} />
      <PasswordField label={t.password} name="password" current={!signup} error={form.error}
        hint={signup ? t.passwordHint : undefined} />
      {signup
        ? <PasswordField label={t.repeatPassword} name="re_password" error={form.error} />
        : <Link className="account-recovery-link text-link" to={`/forgot-password${suffix}`}>{t.forgotten}</Link>}
      <FormError error={form.error} />
      {inactive && <>
        {import.meta.env.VITE_RENTIVA_LOCAL_MAIL && <p className="account-message">{t.localMailNotice}</p>}
        <Link className="text-link" to={`/resend-activation${suffix}`}>{t.resend}</Link>
      </>}
      <SubmitButton pending={form.pending} arrow>{signup ? t.register : t.login}</SubmitButton>
    </form>
    <GoogleSignIn signup={signup} />
    <div className="auth-alternative">
      <p>{signup ? t.existing : t.newHere} <Link className="text-link" to={`${signup ? '/login' : '/register'}${suffix}`}>{signup ? t.login : t.register}</Link></p>
      {signup && <Link className="auth-secondary-link" to={`/resend-activation${suffix}`}>{t.resend}</Link>}
    </div>
  </>
}

function EmailRequest({ resend, suffix }: { resend: boolean; suffix: string }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const form = useAccountForm('invalid')
  if (form.done) return <MailResult message={resend ? t.resendSent : t.resetSent} suffix={suffix} />
  return <>
    <span className="account-emblem"><Mail size={24} aria-hidden="true" /></span>
    <h1>{resend ? t.resend : t.recover}</h1>
    <p className="auth-intro">{resend ? t.resendIntro : t.recoverIntro}</p>
    {import.meta.env.VITE_RENTIVA_LOCAL_MAIL && <p className="account-message">{t.localMailNotice}</p>}
    <form className="account-form" onSubmit={(event) => form.submit(event, async (data) => {
      await apiRequest(`auth/users/${resend ? 'resend_activation' : 'reset_password'}/`, locale, jsonBody('POST', fields(data, 'email')))
    })}>
      <EmailField label={t.email} error={form.error} />
      <FormError error={form.error} />
      <SubmitButton pending={form.pending} arrow>{resend ? t.resend : t.sendReset}</SubmitButton>
    </form>
    <div className="auth-alternative"><Link className="text-link" to={`/login${suffix}`}>{t.login}</Link></div>
  </>
}

function EmailLinkAction({ mode }: { mode: 'activate' | 'confirm-email' }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const { uid, token } = useParams()
  const activation = mode === 'activate'
  const [error, setError] = useState<unknown>()
  const [attempt, setAttempt] = useState(0)
  const inFlight = useRef<Promise<unknown> | undefined>(undefined)

  useEffect(() => {
    let active = true
    let listening = false
    function confirm() {
      if (listening || document.visibilityState !== 'visible' || window.self !== window.top) return
      listening = true
      // StrictMode re-subscribes to the same POST. GET and hidden previews leave the token intact.
      inFlight.current ??= apiRequest(
        `auth/users/${activation ? 'activation' : 'confirm-email-change'}/`, locale,
        jsonBody('POST', { uid, token }),
      )
      void inFlight.current.then(async () => {
        if (!active) return
        if (!activation) await recheckSession(locale)
        finishAccountAction(activation ? 'activated' : 'email', activation ? consumeActivationEntry() : undefined)
      }, (reason: unknown) => {
        if (active) setError(reason)
      })
    }
    confirm()
    document.addEventListener('visibilitychange', confirm)
    return () => { active = false; document.removeEventListener('visibilitychange', confirm) }
  }, [activation, attempt, locale, token, uid])

  const message = error ? describeAccountError(error, t, 'expired') : undefined
  return <>
    <span className="account-emblem"><Mail size={24} aria-hidden="true" /></span>
    <h1>{activation ? t.activation : t.confirmEmail}</h1>
    {message ? <>
      <StatusMessage tone="error">{message.text}</StatusMessage>
      {message.text !== t.expired && <button className="button button-secondary account-submit" type="button" onClick={() => {
        inFlight.current = undefined
        setError(undefined)
        setAttempt(attempt + 1)
      }}>{t.retry}</button>}
      <div className="auth-alternative">
        <Link className="text-link" to={activation ? '/resend-activation' : '/login'}>
          {activation ? t.resend : t.login}
        </Link>
      </div>
    </> : <StatusMessage tone="pending">{activation ? t.activating : t.confirming}</StatusMessage>}
  </>
}

function ResetPassword() {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const { uid, token } = useParams()
  const form = useAccountForm('expired')
  async function submit(data: FormData) {
    const passwords = fields(data, 'new_password', 're_new_password')
    if (passwords.new_password !== passwords.re_new_password) throw new RequestError(400, { re_new_password: true })
    await apiRequest('auth/users/reset_password_confirm/', locale, jsonBody('POST', { uid, token, ...passwords }))
    await recheckSession(locale)
    finishAccountAction('password')
  }
  return <>
    <span className="account-emblem"><KeyRound size={24} aria-hidden="true" /></span>
    <h1>{t.recover}</h1>
    <form className="account-form" onSubmit={(event) => form.submit(event, submit)}>
      <PasswordField label={t.newPassword} name="new_password" hint={t.passwordHint} error={form.error} />
      <PasswordField label={t.repeatPassword} name="re_new_password" error={form.error} />
      <FormError error={form.error} />
      <SubmitButton pending={form.pending} arrow>{t.save}</SubmitButton>
    </form>
    <div className="auth-alternative">
      <Link className="text-link" to="/forgot-password">{t.sendReset}</Link>
    </div>
  </>
}
