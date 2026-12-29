import { CalendarDays, Check, ChevronRight, LayoutDashboard, LockKeyhole, Mail, ShoppingBag, UserRound, Wallet } from 'lucide-react'
import { Link, NavLink, Navigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { FetchState, Forward } from '../catalog/ui'
import { copy } from '../copy'
import PageMeta from '../PageMeta'
import { usePreferences } from '../preferences'
import { jsonBody, RequestError, useConnection } from '../requests'
import { StatusMessage } from '../feedback'
import type { Identity, Profile } from './api'
import { useIdentityDetails, useProfile, useProfileEdit } from './api'
import ProfileAvatar from './Avatar'
import { accountCopy } from './copy'
import { AccountField, EmailField, PasswordField, SubmitButton, fields, FormError, useAccountForm } from './forms'
import { endLocalSession, finishAccountAction, restoreSession, sessionRequest, useSession } from './session'
import SignOutButton from './SignOutButton'
import CloseAccount from './CloseAccount'
import { moneyCopy } from '../wallet/copy'

type Panel = 'profile' | 'security'

export default function ProfilePage({ panel }: { panel: Panel }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const general = copy[locale]
  const { status } = useSession()
  const online = useConnection()
  const identity = useIdentityDetails(locale)
  const profile = useProfile(locale)
  const money = moneyCopy[locale]
  if (status === 'guest') return <Navigate to="/login" replace state={{ fromAccount: true }} />
  const error = status === 'unavailable' || !online ? new Error(t.failed) : identity.error ?? profile.error
  const user = error ? undefined : identity.data
  const particulars = profile.data
  const routes = [
    { to: '/account/overview', name: t.overview, Icon: LayoutDashboard },
    { to: '/account/bookings', name: t.bookings, Icon: CalendarDays },
    { to: '/account', name: t.profile, Icon: UserRound },
    { to: '/account/security', name: t.security, Icon: LockKeyhole },
    { to: '/account/wallet', name: money.wallet, Icon: Wallet },
  ]
  const PanelIcon = panel === 'profile' ? UserRound : LockKeyhole
  return <div className="wrap inner-page account-page">
    <PageMeta title={panel === 'profile' ? t.account : t[panel]} noIndex />
    <div className="breadcrumbs"><Link to="/">{general.home}</Link><Forward /><span>{t.account}</span></div>
    <header className="account-overview">
      <div className="account-overview-content">
        <span className="account-overview-mark"><PanelIcon size={23} aria-hidden="true" /></span>
        <div><p>{user?.first_name ? <>{t.welcome} <bdi>{user.first_name}</bdi></> : t.account}</p>
          <h1>{t[panel]}</h1>
          <p className="account-overview-intro">{panel === 'profile' ? t.accountIntro : t.securityIntro}</p></div>
      </div>
      <Link to="/cart" className="account-cart-link"><ShoppingBag size={18} aria-hidden="true" />{general.cart}<ChevronRight className="account-forward" size={17} aria-hidden="true" /></Link>
    </header>
    <div className="account-body">
      {status === 'active' && <aside className="account-sidebar">
        <nav aria-label={t.account}>
          {routes.map(({ to, name, Icon }) => <NavLink to={to} end key={to}>
            <Icon size={19} aria-hidden="true" />{name}<ChevronRight className="account-forward sidebar-arrow" size={16} aria-hidden="true" />
          </NavLink>)}
        </nav>
        <div className="account-sidebar-footer"><SignOutButton className="account-exit" /></div>
      </aside>}
      <div className="account-content">
        {error || !user || !particulars ? <FetchState error={error} retry={!online ? undefined : () => {
          if (status === 'unavailable') void restoreSession()
          else { void identity.refetch(); void profile.refetch() }
        }} /> : <>
          {panel === 'profile' && <ProfileDetails user={user} profile={particulars} />}
          {panel === 'security' && <Security user={user} />}
        </>}
      </div>
    </div>
  </div>
}

function ProfileDetails({ user, profile }: { user: Identity; profile: Profile }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const { version } = useSession()
  const client = useQueryClient()
  const details = useAccountForm('invalid')
  const contact = useAccountForm('invalid')
  const saveProfile = useProfileEdit(locale)
  return <>
    <section className="account-surface">
      <header><h2>{t.info}</h2><p className="muted">{t.profileIntro}</p></header>
      <p>{locale === 'ar' ? 'رقم الحساب للعروض الهاتفية' : 'Account ID for phone quotes'} · <bdi>{user.id}</bdi></p>
      <div className="account-photo-section"><ProfileAvatar avatar={profile.avatar} /></div>
      <form className="account-form" onSubmit={(event) => details.submit(event, async (data) => {
        const identity = await sessionRequest<Identity>('auth/users/me/', locale, jsonBody('PATCH', fields(data, 'first_name', 'last_name')))
        client.setQueriesData({ queryKey: ['account-identity', version], exact: true }, identity)
      })}>
        <div className="account-fields-pair">
          <AccountField label={t.firstName} name="first_name" autoComplete="given-name" dir="auto" required minLength={2} maxLength={150} defaultValue={user.first_name} error={details.error} />
          <AccountField label={t.lastName} name="last_name" autoComplete="family-name" dir="auto" required minLength={2} maxLength={150} defaultValue={user.last_name} error={details.error} />
        </div>
        <FormError error={details.error} />
        <SaveRow pending={details.pending} message={details.done ? t.nameSaved : undefined} label={t.saveName} />
      </form>
    </section>
    <section className="account-surface">
      <header><h2>{t.contact}</h2></header>
      <form className="account-form" onSubmit={(event) => contact.submit(event, async (data) => {
        await saveProfile.mutateAsync(fields(data, 'phone', 'organization_name'))
      })}>
        <div className="account-fields-pair">
          <AccountField label={t.phone} name="phone" type="tel" autoComplete="tel" dir="ltr" maxLength={16}
            defaultValue={profile.phone} hint={t.optional} error={contact.error} />
          <AccountField label={t.organization} name="organization_name" autoComplete="organization" dir="auto" maxLength={200}
            defaultValue={profile.organization_name} hint={t.optional} error={contact.error} />
        </div>
        <FormError error={contact.error} />
        <SaveRow pending={contact.pending} message={contact.done ? t.contactSaved : undefined} label={t.saveContact} />
      </form>
    </section>
  </>
}

function SaveRow({ pending, message, label }: { pending?: boolean; message?: string; label: string }) {
  return <div className="account-save-row"><SubmitButton pending={pending}>{label}</SubmitButton>
    {message && <span role="status"><Check size={17} aria-hidden="true" />{message}</span>}</div>
}

function Security({ user }: { user: Identity }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const address = useAccountForm('invalid')
  const password = useAccountForm('invalid')
  const changing = user.has_usable_password
  return <>
    <section className="account-surface">
      <header><h2>{t.changeEmail}</h2><p className="muted">{t.emailIntro}</p></header>
      <div className="account-current-email">
        <Mail size={19} aria-hidden="true" /><div><span>{t.currentEmail}</span><bdi>{user.email}</bdi></div>
      </div>
      {changing ? <form className="account-form" onSubmit={(event) => {
        const form = event.currentTarget
        address.submit(event, async (data) => {
          await sessionRequest('auth/users/change-email/', locale, jsonBody('POST', fields(data, 'email', 'current_password')))
          form.reset()
        })
      }}>
        <EmailField label={t.newEmail} error={address.error} />
        <PasswordField label={t.currentPassword} name="current_password" current error={address.error} />
        <FormError error={address.error} />
        {address.done && <StatusMessage tone="pending">
          {import.meta.env.VITE_RENTIVA_LOCAL_MAIL ? t.localMailNotice : t.confirmationSent}
        </StatusMessage>}
        <div className="account-save-row"><SubmitButton pending={address.pending}>{t.sendConfirmation}</SubmitButton></div>
      </form> : <p className="account-message">{t.setPasswordFirst}</p>}
    </section>
    <section className="account-surface">
      <header><h2>{changing ? t.changePassword : t.setPassword}</h2><p className="muted">{t.passwordIntro}</p></header>
      <form className="account-form" onSubmit={(event) => password.submit(event, async (data) => {
        const values = fields(data, 'current_password', 'new_password', 're_new_password')
        if (values.new_password !== values.re_new_password) throw new RequestError(400, { re_new_password: true })
        await sessionRequest(`auth/users/${changing ? 'set_password' : 'set-new-password'}/`, locale,
          jsonBody('POST', changing ? values : { new_password: values.new_password }))
        endLocalSession()
        finishAccountAction('password')
      })}>
        {changing && <PasswordField label={t.currentPassword} name="current_password" current error={password.error} />}
        <div className="account-fields-pair">
          <PasswordField label={t.newPassword} name="new_password" hint={t.passwordHint} error={password.error} />
          <PasswordField label={t.repeatPassword} name="re_new_password" error={password.error} />
        </div>
        <FormError error={password.error} />
        <div className="account-save-row"><SubmitButton pending={password.pending}>{changing ? t.changePassword : t.setPassword}</SubmitButton></div>
      </form>
    </section>
    <CloseAccount hasPassword={changing} />
  </>
}
