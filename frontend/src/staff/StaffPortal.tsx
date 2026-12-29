import { lazy, Suspense, useLayoutEffect, useRef, useState } from 'react'
import { ArrowLeft, CalendarDays, Landmark, LockKeyhole, Wallet } from 'lucide-react'
import { Link, matchPath, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import StaffTransition from './StaffTransition'
import StaffAccount from './StaffAccount'
import StaffNavigation from './StaffNavigation'
import PortalSwitchButton from './PortalSwitchButton'
import { accountCopy } from '../account/copy'
import { EmailField, FormError, PasswordField, SubmitButton, useAccountForm } from '../account/forms'
import { login, restoreSession, useSession } from '../account/session'
import { copy } from '../copy'
import { StatusMessage } from '../feedback'
import { Logo } from '../Header'
import LoadingState from '../LoadingState'
import PageMeta from '../PageMeta'
import { usePreferences } from '../preferences'
import { useConnection } from '../requests'
import { moneyCopy } from '../wallet/copy'
import { useStaffEntry } from './entry'
import { usePortalVerification, useStaffCapabilities } from './api'
import { StaffActionVerification, StaffLocked } from './StaffVerification'
import './staff.css'

const Operations = lazy(() => import('./Operations'))
const FinancePage = lazy(() => import('../wallet/FinancePage'))
const FinanceTopupPage = lazy(() => import('../wallet/FinancePage').then((module) => ({ default: module.FinanceTopupPage })))
const FinanceDestinationReviewPage = lazy(() => import('../wallet/FinancePage').then((module) => ({ default: module.FinanceDestinationReviewPage })))
const FinanceRefundPage = lazy(() => import('../wallet/FinancePage').then((module) => ({ default: module.FinanceRefundPage })))
const TopupChannelPage = lazy(() => import('../wallet/TopupChannelPage'))

const financeDetailPages = [
  { path: 'topups/:id', Page: FinanceTopupPage, title: 'topupDetails', queue: 'topups' },
  { path: 'refunds/:id', Page: FinanceRefundPage, title: 'refundDetails', queue: 'refunds' },
  { path: 'refunds/reviews/:id', Page: FinanceDestinationReviewPage, title: 'destinationReview', queue: 'refunds' },
] as const

const staffCopy = {
  ar: {
    portal: 'بوابة الفريق',
    signIn: 'دخول الفريق',
    signInIntro: 'سجّل الدخول بحساب العمل للوصول إلى الأقسام الممنوحة لك.',
    access: 'صلاحية الدخول',
    staffOnly: 'يتطلب الدخول إلى بوابة الفريق حسابًا بصلاحية موظف.',
    noWorkspace: 'ستظهر مساحة العمل الخاصة بدورك عند إتاحتها.',
    notFound: 'صفحة الفريق غير موجودة',
    back: 'العودة إلى بوابة الفريق',
    financeNav: 'المالية',
    receivingNav: 'حساب الاستلام',
    storeReturn: 'العودة إلى المتجر',
    store: 'المتجر',
    preferences: 'التفضيلات',
    language: 'اللغة',
    theme: 'المظهر',
  },
  en: {
    portal: 'Staff portal',
    signIn: 'Staff sign-in',
    signInIntro: 'Sign in with your work account to access your assigned areas.',
    access: 'Access to the portal',
    staffOnly: 'The staff portal requires an account with a staff permission.',
    noWorkspace: 'Your workspace will appear here when it becomes available.',
    notFound: 'Staff page not found',
    back: 'Back to the staff portal',
    financeNav: 'Finance',
    receivingNav: 'Receiving account',
    storeReturn: 'Back to store',
    store: 'Store',
    preferences: 'Preferences',
    language: 'Language',
    theme: 'Appearance',
  },
}

function StoreReturn() {
  const { locale } = usePreferences()
  const t = staffCopy[locale]
  const navigate = useNavigate()
  const curtain = useRef<HTMLDialogElement>(null)
  const [leaving, setLeaving] = useState(false)
  useLayoutEffect(() => {
    if (leaving) curtain.current?.showModal()
  }, [leaving])
  return <>
    <PortalSwitchButton direction="return" className="rv-store-return" label={t.storeReturn} shortLabel={t.store}
      onClick={() => setLeaving(true)} />
    {leaving && <dialog className="staff-curtain" ref={curtain} aria-label={t.storeReturn} onCancel={event => event.preventDefault()}>
      <StaffTransition back finish={() => { void navigate('/') }} />
    </dialog>}
  </>
}

function StaffLogin() {
  const { locale } = usePreferences()
  const t = staffCopy[locale]
  const account = accountCopy[locale]
  const { status } = useSession()
  const online = useConnection()
  const location = useLocation()
  const form = useAccountForm('credentials')
  const returnTo: unknown = location.state?.returnTo
  const query = location.state?.search
  const search = typeof query === 'string' && /^\?(?:(?:page=\d+|day=\d{4}-\d{2}-\d{2})&?){1,2}$/.test(query) ? query : ''
  const destination = typeof returnTo === 'string' && /^\/staff\/(?:today|calendar|quotes|bookings(?:\/[a-fA-F0-9-]{36})?|topup-channel|finance(?:\/topups\/[\w-]+|\/refunds(?:\/(?:reviews\/)?[\w-]+)?|\/sources)?)\/?$/.test(returnTo)
    ? returnTo + search : '/staff'

  if (status === 'active') return <Navigate to={destination} replace />
  if (status === 'loading') return <LoadingState />

  return <section className="staff-sign-in">
    <PageMeta title={t.signIn} noIndex />
    <span className="account-emblem"><LockKeyhole size={22} aria-hidden="true" /></span>
    <h1>{t.signIn}</h1>
    <p>{t.signInIntro}</p>
    {status === 'unavailable' || !online
      ? <StaffNotice message={!online ? moneyCopy[locale].offline : account.failed}
        retry={online ? () => { void restoreSession() } : undefined} />
      : <form className="account-form" onSubmit={(event) => form.submit(event, async (data) => {
        await login(String(data.get('email')).trim(), String(data.get('password')), locale)
      })}>
        <EmailField label={account.email} autoComplete="username" error={form.error} />
        <PasswordField label={account.password} name="password" current error={form.error} />
        <FormError error={form.error} />
        <SubmitButton pending={form.pending}>{t.signIn}</SubmitButton>
      </form>}
  </section>
}

function StaffNotice({ title, message, retry }: { title?: string; message: string; retry?: () => void }) {
  const { locale } = usePreferences()
  const t = staffCopy[locale]
  return <section className="staff-notice">
    <PageMeta title={title ?? t.portal} noIndex />
    {title && <h1>{title}</h1>}
    <StatusMessage tone="error">{message}</StatusMessage>
    {retry && <button type="button" className="button button-secondary" onClick={retry}>{moneyCopy[locale].retry}</button>}
  </section>
}

function FinanceRequired({ granted }: { granted: boolean }) {
  const { locale } = usePreferences()
  return granted ? <Outlet /> : <StaffNotice title={staffCopy[locale].access} message={moneyCopy[locale].forbidden} />
}

export default function StaffPortal() {
  const { locale, failed } = usePreferences()
  const t = staffCopy[locale]
  const money = moneyCopy[locale]
  const general = copy[locale]
  const { pathname, search } = useLocation()
  const { status, version } = useSession()
  const online = useConnection()
  const entry = useStaffEntry(version)
  const [Today] = useState(() => entry?.destination === '/staff/today' && entry.Landing ? entry.Landing : Operations)
  const [Topups] = useState(() => entry?.destination === '/staff/finance' && entry.Landing ? entry.Landing : FinancePage)
  const [Channel] = useState(() => entry?.destination === '/staff/topup-channel' && entry.Landing ? entry.Landing : TopupChannelPage)
  const isLogin = /^\/staff\/login\/?$/i.test(pathname)
  const access = useStaffCapabilities(locale, !isLogin)
  const verification = usePortalVerification(locale, !isLogin && status === 'active' && !!access.data?.grants.length)
  const portal = verification.data
  const unlocked = portal?.state === 'disabled' || (portal?.state === 'ready' && portal.origin === window.location.origin)
  const [unlockedVersion, setUnlockedVersion] = useState<number>()
  if (unlocked && version !== unlockedVersion) setUnlockedVersion(version)
  const operations = !access.isError && Boolean(access.data?.grants.includes('operations'))
  const hasFinance = !access.isError && Boolean(access.data?.grants.includes('finance'))
  const canConfigure = !access.isError && Boolean(access.data?.grants.includes('settings.manage'))

  useLayoutEffect(() => {
    window.scrollTo(0, 0)
    document.getElementById('staff-main')?.focus({ preventScroll: true })
  }, [pathname])

  let body
  if (isLogin) body = <StaffLogin />
  else if (status === 'guest') body = <Navigate to="/staff/login" state={{ returnTo: pathname, search }} replace />
  else if (status === 'unavailable') body = <StaffNotice message={accountCopy[locale].failed} retry={() => { void restoreSession() }} />
  else if (!online && !access.data) body = <StaffNotice message={money.offline} />
  else if (access.isError) body = <StaffNotice message={general.loadError} retry={() => { void access.refetch() }} />
  else if (status === 'loading' || !access.data) body = <LoadingState />
  else if (!access.data.grants.length) body = <StaffNotice title={t.access} message={t.staffOnly} />
  else if (!online || verification.isError) body = <StaffNotice message={online ? general.loadError : money.offline}
    retry={online ? () => { void verification.refetch() } : undefined} />
  else if (!portal) body = <LoadingState />
  else if (!unlocked) body = <StaffLocked status={portal} expired={unlockedVersion === version} retry={() => { void verification.refetch() }} />
  else body = <Suspense fallback={<LoadingState layout="page" />}>
    <Routes>
      <Route path="/staff" element={operations ? <Navigate to="/staff/today" replace /> : hasFinance ? <Navigate to="/staff/finance" replace /> : canConfigure
        ? <Navigate to="/staff/topup-channel" replace /> : <section className="staff-notice">
          <PageMeta title={t.portal} noIndex /><h1>{t.portal}</h1><p>{t.noWorkspace}</p>
        </section>} />
      {['today', 'calendar', 'bookings', 'bookings/:id', 'quotes'].map(path =>
        <Route key={path} path={'/staff/' + path} element={operations ? (path === 'today' ? <Today /> : <Operations key={pathname} section={path} />)
          : <StaffNotice title={t.access} message={locale === 'ar' ? 'تحتاج إلى صلاحية العمليات.' : 'Operations access required.'} />} />)}
      <Route path="/staff/finance" element={<FinanceRequired granted={hasFinance} />}>
        <Route index element={<Topups />} />
        <Route path="refunds" element={<FinancePage queue="refunds" />} />
        <Route path="sources" element={<FinancePage queue="sources" />} />
        {financeDetailPages.map(({ path, Page }) => <Route key={path} path={path} element={<Page />} />)}
      </Route>
      <Route path="/staff/topup-channel" element={canConfigure ? <Channel />
        : <StaffNotice title={t.access} message={money.settingsRequired} />} />
      <Route path="*" element={<section className="staff-notice">
        <PageMeta title={t.notFound} noIndex /><h1>{t.notFound}</h1><Link to="/staff">{t.back}</Link>
      </section>} />
    </Routes>
  </Suspense>

  const sections = unlocked ? [
    ...(operations ? [{ to: '/staff/today', label: locale === 'ar' ? 'العمليات' : 'Operations', icon: CalendarDays }] : []),
    ...(hasFinance ? [{ to: '/staff/finance', label: t.financeNav, icon: Landmark }] : []),
    ...(canConfigure ? [{ to: '/staff/topup-channel', label: t.receivingNav, icon: Wallet }] : []),
  ] : []
  const landing = unlocked && status === 'active' && !access.isError && !access.isLoading
  const finance = landing && hasFinance && /^\/staff\/finance(?:\/(?:refunds|sources))?\/?$/i.test(pathname)
  const receiving = landing && canConfigure && /^\/staff\/topup-channel\/?$/i.test(pathname)
  const showHero = finance || receiving
  const detail = landing && online && !verification.isError && hasFinance
    ? financeDetailPages.find(({ path }) => matchPath(`/staff/finance/${path}`, pathname))
    : undefined

  return <div className="rv-team">
    <a href="#staff-main" className="skip-link">{general.skip}</a>
    <header className={showHero || detail ? 'rv-mast rv-with-title' : 'rv-mast'}>
      <div className="rv-art" aria-hidden="true"><div /></div>
      <div className="rv-bar rv-width">
        <div className="rv-brand">
          <Logo to="/staff" label={`Rentiva · ${t.portal}`} />
          <span aria-hidden="true">{t.portal}</span>
        </div>
        {sections.length > 0 && <StaffNavigation key={`navigation:${pathname}`} items={sections} title={t.portal} />}
        <div className="rv-team-tools">
          <StoreReturn />
          <StaffAccount key={`account:${pathname}`} signedIn={status === 'active'} />
        </div>
      </div>
      {showHero && <div className="rv-heading rv-width">
        <h1>{finance ? money.finance : money.channelSettings}</h1>
        <p>{finance ? money.financeIntro : money.channelSettingsIntro}</p>
      </div>}
      {detail && <div className="rv-heading rv-detail-heading rv-width">
        <Link className="rv-detail-back" to={detail.queue === 'topups' ? '/staff/finance' : '/staff/finance/refunds'}>
          <ArrowLeft className="forward" size={16} aria-hidden="true" />{money[detail.queue]}
        </Link>
        <h1>{money[detail.title]}</h1>
      </div>}
    </header>
    <main id="staff-main" className="staff-main" tabIndex={-1}>
      {failed && <div className="wrap staff-feedback"><StatusMessage tone="error">{accountCopy[locale].failed}</StatusMessage></div>}
      <div key={version}>{body}</div>
    </main>
    {status === 'active' && <StaffActionVerification key={version} />}
  </div>
}
