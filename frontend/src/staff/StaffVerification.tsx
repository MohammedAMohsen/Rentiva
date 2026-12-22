import { useEffect, useLayoutEffect, useId, useRef, useState, useSyncExternalStore } from 'react'
import { Clock3, Fingerprint, KeyRound, LoaderCircle, RotateCcw, ShieldAlert, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { accountCopy } from '../account/copy'
import { EmailField, FormError, PasswordField, SubmitButton, useAccountForm } from '../account/forms'
import { login, useSession } from '../account/session'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import StaffTransition from './StaffTransition'
import { RequestError, useConnection } from '../requests'
import {
  pendingStaffAction, performPasskey, readPortalStatus, subscribeVerification,
} from './verification'
import type { ActionTarget, PortalStatus } from './verification'
import './staff-verification.css'

const copy = {
  ar: {
    title: 'تحقّق للمتابعة إلى بوابة الفريق', intro: 'استخدم البصمة أو الوجه أو رمز قفل جهازك لتأكيد هويتك.',
    actionTitle: 'تحقّق لتأكيد الإجراء المالي', actionIntro: 'استخدم مفتاح مرور العمل لتأكيد الإجراء الذي راجعته.',
    proceed: 'المتابعة بمفتاح مرور', cancel: 'إلغاء', waiting: 'جارٍ التحقق…', retry: 'إعادة المحاولة',
    unavailable: 'تعذّر التحقق. حاول مرة أخرى.', rejected: 'تعذّر تأكيد المفتاح أو انتهت صلاحية الطلب.',
    browser: 'يلزم متصفح حديث يدعم مفاتيح المرور.', interrupted: 'أُلغي التحقق. يمكنك المحاولة مجددًا.',
    login: 'جدّد دخولك بحساب العمل هنا، ثم تابع بمفتاح المرور.', signIn: 'تسجيل الدخول',
    wrongOrigin: 'افتح معاينة بوابة الفريق على عنوان التحقق المعتمد.', openOrigin: 'فتح عنوان التحقق',
    enrollment: 'تسجيل مفتاح مرور مُعتمد', code: 'رمز التفعيل من المسؤول', register: 'تسجيل مفتاح المرور',
    invalidCode: 'رمز التفعيل غير صالح أو انتهت مدته.', enrolled: 'تم تسجيل المفتاح. تحقّق به للمتابعة.',
    needsEnrollment: 'اطلب من مسؤول الفريق رمزًا لمرة واحدة لتسجيل هذا المفتاح. بعد التسجيل يكفي مفتاح المرور.',
    back: 'العودة إلى التحقق', noAccess: 'هذا الحساب لا يملك صلاحية دخول بوابة الفريق.',
    locked: 'بوابة الفريق مقفلة', lockedHint: 'تحقّق بمفتاح المرور للعودة إلى مساحة العمل.',
    store: 'العودة إلى المتجر', preparing: 'جارٍ فتح بوابة الفريق…', checking: 'جارٍ التحقق من صلاحية الدخول…',
    loadFailed: 'تعذّر تحميل بوابة الفريق. حاول مرة أخرى.', offline: 'تعذّر الاتصال بالخادم. تحقّق من اتصالك ثم أعد المحاولة.',
    expired: 'انتهت صلاحية الوصول الإداري. تحقّق مجددًا للمتابعة.',
  },
  en: {
    title: 'Verify access to the staff portal', intro: 'Confirm your identity with your fingerprint, face or device PIN.',
    actionTitle: 'Verify this financial action', actionIntro: 'Use your work passkey to confirm the action you reviewed.',
    proceed: 'Continue with a passkey', cancel: 'Cancel', waiting: 'Verifying…', retry: 'Try again',
    unavailable: 'Verification is unavailable. Try again.', rejected: 'The passkey could not be verified or the request expired.',
    browser: 'Use a current browser that supports passkeys.', interrupted: 'Verification was cancelled. You can try again.',
    login: 'Sign in to your work account here, then continue with your passkey.', signIn: 'Sign in',
    wrongOrigin: 'Open the staff portal on its configured verification address.', openOrigin: 'Open verification address',
    enrollment: 'Register an approved passkey', code: 'Activation code from your administrator', register: 'Register passkey',
    invalidCode: 'The activation code is invalid or expired.', enrolled: 'Passkey registered. Verify it to continue.',
    needsEnrollment: 'Ask your team manager for a one-time code to register this passkey. Use the passkey on future visits.',
    back: 'Back to verification', noAccess: 'This account does not have access to the staff portal.',
    locked: 'Staff portal locked', lockedHint: 'Verify with your passkey to return to the workspace.',
    store: 'Return to the store', preparing: 'Opening the staff portal…', checking: 'Checking access…',
    loadFailed: 'Could not load the staff portal. Please try again.', offline: 'Could not reach the server. Check your connection and try again.',
    expired: 'Your administrative access has expired. Verify again to continue.',
  },
} as const

export function StaffVerificationDialog({ initial, target, expired, onCancel, onVerified }: {
  initial?: PortalStatus
  expired?: boolean
  target?: ActionTarget
  onCancel: () => void
  onVerified: (proof: string | undefined, signal: AbortSignal) => void | Promise<() => void>
}) {
  const { locale } = usePreferences()
  const { status: accountStatus } = useSession()
  const t = copy[locale]
  const account = accountCopy[locale]
  const form = useAccountForm('credentials')
  const online = useConnection()
  const title = useId()
  const description = useId()
  const [finish, setFinish] = useState<(() => void) | null>(null)
  const [preparing, setPreparing] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const attempt = useRef<AbortController | null>(null)
  const reading = useRef<AbortController | null>(null)
  const [status, setStatus] = useState(initial)
  const [enroll, setEnroll] = useState(initial?.state === 'enrollment_required')
  const [code, setCode] = useState('')
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')
  const [registered, setRegistered] = useState(false)
  const [retry, setRetry] = useState(0)

  useLayoutEffect(() => {
    const node = dialog.current
    node?.showModal()
    return () => {
      reading.current?.abort()
      attempt.current?.abort()
      node?.close()
    }
  }, [])

  useEffect(() => {
    if ((initial && retry === 0) || target || accountStatus === 'loading') return
    const controller = new AbortController()
    reading.current = controller
    void readPortalStatus(locale, controller.signal).then(async result => {
      if (controller.signal.aborted) return
      if (result.state === 'disabled') {
        const proceed = await onVerified(undefined, controller.signal)
        if (!controller.signal.aborted && proceed) proceed()
        return
      }
      if (!['locked', 'ready', 'login_required', 'enrollment_required'].includes(result.state)) throw new RequestError(502)
      setStatus(result)
      setEnroll(result.state === 'enrollment_required')
    }).catch((reason: unknown) => {
      if (controller.signal.aborted) return
      if (reason instanceof RequestError && reason.status === 401) {
        setStatus({ state: 'login_required', expires_at: null, origin: null })
      } else {
        setError(reason instanceof TypeError ? t.offline
          : reason instanceof RequestError && reason.status === 403 ? t.noAccess : t.unavailable)
      }
    })
    return () => controller.abort()
  }, [accountStatus, initial, locale, onVerified, retry, t.noAccess, t.offline, t.unavailable, target])

  function explain(reason: unknown, loading = false) {
    if (!navigator.onLine || reason instanceof TypeError) return t.offline
    if (reason instanceof DOMException && reason.name === 'NotAllowedError') return t.interrupted
    if (reason instanceof RequestError) {
      switch (reason.code) {
        case 'staff_browser_unsupported': return t.browser
        case 'staff_origin_required': return t.wrongOrigin
        case 'staff_login_required': return t.login
        case 'staff_enrollment_invalid': return t.invalidCode
        case 'staff_verification_failed': return t.rejected
        case 'staff_verification_required': return t.expired
        default: if (reason.status === 403) return t.noAccess
      }
    }
    return loading ? t.loadFailed : t.unavailable
  }

  async function verify() {
    if (attempt.current || form.pending) return
    const controller = new AbortController()
    attempt.current = controller
    let loading = false
    setWorking(true)
    setError('')
    try {
      const result = await performPasskey(locale, target ? 'action' : enroll ? 'enroll' : 'portal',
        controller.signal, target ? { target } : enroll ? { code } : undefined)
      if (controller.signal.aborted) return
      if (enroll && result.state === 'enrolled') {
        setStatus(current => current && { ...current, state: 'locked' })
        setEnroll(false)
        setCode('')
        setRegistered(true)
      } else {
        if (enroll || result.state !== 'ready') throw new RequestError(502)
        loading = true
        setPreparing(true)
        const proceed = await onVerified(result.proof ?? undefined, controller.signal)
        if (!controller.signal.aborted && proceed) setFinish(() => proceed)
      }
    } catch (reason) {
      if (!controller.signal.aborted) {
        if (!target && reason instanceof RequestError && (reason.status === 401 || reason.code === 'staff_login_required')) {
          setStatus({ state: 'login_required', expires_at: null, origin: null })
          setCode('')
          setRegistered(false)
        } else {
          setError(explain(reason, loading))
        }
      }
    } finally {
      if (!controller.signal.aborted) {
        setWorking(false)
        setPreparing(false)
      }
      if (attempt.current === controller) attempt.current = null
    }
  }

  const mismatch = status?.origin && status.origin !== window.location.origin
  const waiting = !status && !target
  const isSigningIn = status?.state === 'login_required'
  const message = !online ? t.offline : error
  const Icon = message ? ShieldAlert : expired ? Clock3 : Fingerprint
  const busy = preparing ? t.preparing : working ? t.waiting : t.checking
  useLayoutEffect(() => {
    const node = dialog.current
    if (!node || finish) return
    const focus = node.querySelector<HTMLElement>(working ? '.staff-verify-cancel'
      : 'input:not(:disabled), button[type=submit]:not(:disabled), .staff-verify-retry, a')
    focus?.focus({ preventScroll: true })
  }, [working, waiting, enroll, isSigningIn, finish, error, online])

  function cancel() {
    if (form.pending || finish) return
    reading.current?.abort()
    attempt.current?.abort()
    onCancel()
  }

  return <dialog ref={dialog} className={finish ? 'staff-curtain' : 'staff-verify-dialog'}
    aria-labelledby={finish ? undefined : title} aria-describedby={finish ? undefined : description}
    aria-label={finish ? t.preparing : undefined}
    onKeyDown={event => {
      if (event.key !== 'Tab') return
      const items = event.currentTarget.querySelectorAll<HTMLElement>('button:enabled, input:enabled, a[href]')
      const first = items[0]
      const last = items[items.length - 1]
      if (finish || !first || event.target === (event.shiftKey ? first : last)) {
        event.preventDefault()
        if (!finish) (event.shiftKey ? last : first)?.focus()
      }
    }}
    onCancel={event => { event.preventDefault(); cancel() }}>
    {finish ? <StaffTransition finish={() => {
      try { finish() } catch (reason) {
        setFinish(null)
        setError(explain(reason, true))
      }
    }} /> : <div className="staff-verify-inner">
      <div className="staff-verify-head">
        <span className="staff-verify-icon"><Icon size={27} strokeWidth={1.7} aria-hidden="true" /></span>
        <button type="button" className="icon-button" aria-label={t.cancel} disabled={form.pending}
          onClick={cancel}><X size={19} aria-hidden="true" /></button>
      </div>
      <h2 id={title}>{target ? t.actionTitle : t.title}</h2>
      <p id={description}>{target ? t.actionIntro : mismatch ? t.wrongOrigin : isSigningIn ? t.login
        : expired && !registered ? t.expired : enroll ? t.needsEnrollment : t.intro}</p>
      {message && <StatusMessage tone="error">{message}</StatusMessage>}
      {mismatch ? <a className="button button-primary" href={status.origin + '/staff'}>{t.openOrigin}</a>
        : isSigningIn ? <form className="account-form" onSubmit={event => form.submit(event, async data => {
          await login(String(data.get('email')).trim(), String(data.get('password')), locale)
          setError('')
          setStatus(undefined)
          setRetry(previous => previous + 1)
        })}>
          <EmailField label={account.email} autoComplete="username" error={form.error} />
          <PasswordField label={account.password} name="password" current error={form.error} />
          <FormError error={form.error} />
          <SubmitButton pending={form.pending}>{t.signIn}</SubmitButton>
        </form> : waiting ? message
        ? <button className="button button-secondary staff-verify-retry" disabled={!online} type="button"
          onClick={() => { setError(''); setRetry(retry + 1) }}>{t.retry}</button>
        : <p className="staff-verify-wait" role="status"><LoaderCircle aria-hidden="true" />{busy}</p>
        : <form onSubmit={event => {
          event.preventDefault()
          if (online) void verify()
        }}>
        {registered && <StatusMessage tone="success">{t.enrolled}</StatusMessage>}
        {enroll && <label>
          {t.code}
          <input value={code} type="password" required maxLength={128} dir="ltr" autoComplete="off" disabled={working}
            onChange={event => setCode(event.currentTarget.value)} />
        </label>}
        <button className="button button-primary" type="submit" disabled={working || !online}>
          {working ? <span role="status" className="staff-verify-wait"><LoaderCircle aria-hidden="true" />{busy}</span>
            : error ? <><RotateCcw size={17} aria-hidden="true" />{t.retry}</>
              : <><KeyRound size={18} strokeWidth={1.8} aria-hidden="true" />{enroll ? t.register : t.proceed}</>}
        </button>
        {!target && !enroll && <button type="button" className="staff-verify-link" disabled={working}
          onClick={() => { setEnroll(true); setError(''); setRegistered(false) }}>{t.enrollment}</button>}
        {enroll && status?.state !== 'enrollment_required' && <button type="button"
          className="staff-verify-link" disabled={working} onClick={() => {
            setEnroll(false); setCode(''); setError('')
          }}>{t.back}</button>}
      </form>}
      <button className="button staff-verify-cancel" type="button" disabled={form.pending} onClick={cancel}>{t.cancel}</button>
    </div>}
  </dialog>
}

export function StaffActionVerification() {
  const request = useSyncExternalStore(subscribeVerification, pendingStaffAction)
  useEffect(() => () => pendingStaffAction()?.finish(), [])
  return request && <StaffVerificationDialog target={request.target}
    onCancel={() => request.finish()} onVerified={request.finish} />
}

export function StaffLocked({ status, retry, expired }: {
  status: PortalStatus; retry: () => void; expired: boolean
}) {
  const { locale } = usePreferences()
  const t = copy[locale]
  const [open, setOpen] = useState(true)
  const action = useSyncExternalStore(subscribeVerification, pendingStaffAction)
  return <section className="staff-notice staff-locked">
    <h1>{t.locked}</h1><p>{t.lockedHint}</p>
    <button type="button" className="button button-primary" onClick={() => setOpen(true)}>{t.proceed}</button>
    <Link to="/">{t.store}</Link>
    {open && !action && <StaffVerificationDialog initial={status} expired={expired} onCancel={() => setOpen(false)}
      onVerified={() => { retry(); setOpen(false) }} />}
  </section>
}
