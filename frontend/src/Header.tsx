import { useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowLeft, CalendarDays, Check, ChevronRight, Globe2, LayoutDashboard, LogIn, MapPin, MessageCircle, Monitor, Moon, Palette, Search, Sparkle, Sun, UserPlus, UserRound, Wallet, X } from 'lucide-react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { flushSync } from 'react-dom'
import { copy } from './copy'
import { dateParams, isPrototype, queryString, useOperatingStatus } from './catalog/api'
import { themes, usePreferences } from './preferences'
import type { Theme } from './preferences'
import { CompareLink } from './discovery/selection'
import { CartLink } from './rental/links'
import { accountCopy } from './account/copy'
import { useSession } from './account/session'
import { useIdentityDetails, usePrivatePhoto, useProfile } from './account/api'
import BlobImage from './account/BlobImage'
import SignOutButton from './account/SignOutButton'
import { useQueryClient } from '@tanstack/react-query'
import { checkEntry, prepareStaffEntry, StaffEntryContext } from './staff/entry'
import { useStaffCapabilities } from './staff/api'
import { StaffVerificationDialog } from './staff/StaffVerification'
import PortalSwitchButton from './staff/PortalSwitchButton'

export function Logo({ id, to = '/', label }: { id?: string; to?: string; label?: string }) {
  const { locale } = usePreferences()
  return (
    <Link id={id} to={to} className="wordmark" aria-label={label ?? `Rentiva — ${copy[locale].home}`}>
      <img className="wordmark-light" src="/brand/rentiva-logo-light.svg" width="144" height="45" alt="" />
      <img className="wordmark-dark" src="/brand/rentiva-logo-dark.svg" width="144" height="45" alt="" />
    </Link>
  )
}

type PreferencePanel = 'main' | 'language' | 'appearance'
const themeIcons = { system: Monitor, light: Sun, dark: Moon }

export function AccountPreferences() {
  const { locale, theme, stillBanner, pending, failed, setLocale, setTheme, setStillBanner } = usePreferences()
  const t = copy[locale]
  const a = accountCopy[locale]
  const { status } = useSession()
  const signedIn = !isPrototype && status === 'active'
  const identity = useIdentityDetails(locale)
  const profile = useProfile(locale)
  const photo = usePrivatePhoto(signedIn ? profile.data?.avatar ?? null : null, locale)
  const name = identity.data?.full_name.trim()
  const initial = name?.match(/[\p{L}\p{N}]/u)?.[0]?.toLocaleUpperCase(locale)
  const avatarFallback = initial ? <bdi>{initial}</bdi> : <UserRound size={18} strokeWidth={1.7} />
  const { pathname } = useLocation()
  const cart = pathname === '/cart' ? '?next=cart' : ''
  const [panel, setPanel] = useState<PreferencePanel | null>(null)
  const accountTitle = signedIn ? name || a.account : t.accountMenu
  const panelTitle = panel === 'language' ? t.languageName : panel === 'appearance' ? t.preferences : accountTitle
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const back = useRef<HTMLButtonElement>(null)
  const first = useRef<HTMLElement>(null)

  useLayoutEffect(() => {
    if (panel === 'main') first.current?.focus()
    else if (panel) back.current?.focus()
  }, [panel])

  useEffect(() => {
    if (!panel) return

    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setPanel(null)
    }

    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [panel])

  function close() {
    setPanel(null)
    trigger.current?.focus()
  }

  function chooseTheme(value: Theme) {
    if (value === theme) return
    if (document.startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      document.startViewTransition(() => flushSync(() => setTheme(value)))
    } else {
      setTheme(value)
    }
  }

  const preferences = [
    { key: 'language' as const, Icon: Globe2, title: t.languageName, value: locale === 'ar' ? t.arabic : t.english },
    { key: 'appearance' as const, Icon: Palette, title: t.preferences, value: t[theme] },
  ]
  const entries = isPrototype ? [] : status === 'active'
    ? [
      { to: '/account/overview', Icon: LayoutDashboard, name: a.overview },
      { to: '/account/bookings', Icon: CalendarDays, name: a.bookings },
      { to: '/account', Icon: UserRound, name: a.profile },
      { to: '/account/wallet', Icon: Wallet, name: a.wallet },
    ]
    : status === 'guest' ? [{ to: `/login${cart}`, Icon: LogIn, name: a.login }, { to: `/register${cart}`, Icon: UserPlus, name: a.register }] : []

  return (
    <div className="account-control" ref={root} onKeyDown={(event) => {
      if (event.key !== 'Escape' || !panel) return
      event.stopPropagation()
      if (panel === 'main') close()
      else setPanel('main')
    }} onBlur={(event) => {
      if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setPanel(null)
    }}>
      <button className="header-tool header-tool-account" data-signed-in={signedIn || undefined} ref={trigger} type="button"
        aria-label={signedIn ? [a.account, name, a.signedInLabel].filter(Boolean).join(' · ') : t.accountMenu}
        title={signedIn ? name || a.account : t.headerAccount}
        aria-expanded={panel !== null} aria-controls={panel ? 'account-panel' : undefined}
        onClick={() => setPanel(panel ? null : 'main')}>
        {signedIn
          ? <span className="header-tool-avatar" aria-hidden="true">
            {photo.data ? <BlobImage blob={photo.data} alt="" fallback={avatarFallback} /> : avatarFallback}
          </span>
          : <UserRound className="header-tool-guest" size={25} strokeWidth={1.65} aria-hidden="true" />}
      </button>
      {panel && <section id="account-panel" className="account-panel" aria-labelledby="account-panel-heading">
        <div className="account-panel-title">
          {panel !== 'main' && <button type="button" ref={back} className="icon-button back-icon" aria-label={t.previous}
            onClick={() => setPanel('main')}><ArrowLeft size={19} aria-hidden="true" /></button>}
          <h2 id="account-panel-heading"><bdi>{panelTitle}</bdi></h2>
          <button type="button" className="icon-button close-preferences" aria-label={t.close} onClick={close}>
            <X size={19} aria-hidden="true" />
          </button>
        </div>
        {panel === 'main' && entries.map(({ to, Icon, name }, index) => (
          <Link className="preference-row" key={to} to={to} ref={index === 0 ? (element) => { first.current = element } : undefined}
            onClick={() => setPanel(null)}>
            <span className="preference-icon"><Icon size={19} aria-hidden="true" /></span>
            <span className="preference-label"><strong>{name}</strong></span>
            <ChevronRight className="forward" size={17} aria-hidden="true" />
          </Link>
        ))}
        {panel === 'main' && preferences.map(({ key, Icon, title, value }, index) => (
          <button className="preference-row" type="button" key={key}
            ref={index === 0 && entries.length === 0 ? (element) => { first.current = element } : undefined} onClick={() => setPanel(key)}>
            <span className="preference-icon"><Icon size={19} aria-hidden="true" /></span>
            <span className="preference-label"><strong>{title}</strong><small>{value}</small></span>
            <ChevronRight className="forward" size={17} aria-hidden="true" />
          </button>
        ))}
        {panel === 'main' && signedIn && <div className="account-menu-footer">
          <SignOutButton className="account-menu-exit" onSignedOut={() => setPanel(null)} />
        </div>}
        {panel === 'language' && <fieldset className="preference-options" disabled={pending}>
          <legend className="sr-only">{t.languageName}</legend>
          {(['ar', 'en'] as const).map((value) => <label className="preference-row" key={value}>
            <input type="radio" name="locale" value={value} checked={locale === value} onChange={() => setLocale(value)} />
            <strong lang={value}>{value === 'ar' ? 'العربية' : 'English'}</strong>
            {locale === value && <Check size={19} className="selection-check" aria-hidden="true" />}
          </label>)}
        </fieldset>}
        {panel === 'appearance' && <fieldset className="preference-options" disabled={pending}>
          <legend className="sr-only">{t.preferences}</legend>
          {themes.map((value) => {
            const Icon = themeIcons[value]
            return <label className="preference-row" key={value}>
              <input type="radio" name="theme" value={value} checked={theme === value} onChange={() => chooseTheme(value)} />
              <span className={`preference-icon preview-${value}`}><Icon size={19} aria-hidden="true" /></span>
              <span className="preference-label"><strong>{t[value]}</strong><small>{t.themeHints[value]}</small></span>
              {theme === value && <Check size={19} className="selection-check" aria-hidden="true" />}
            </label>
          })}
        </fieldset>}
        {panel !== 'main' && pending && <p className="preference-feedback" role="status">{t.loading}</p>}
        {panel !== 'main' && failed && <p className="preference-feedback field-error" role="alert">{a.failed}</p>}
        {panel === 'appearance' && <label className="motion-preference">
          <input type="checkbox" checked={stillBanner} onChange={(event) => setStillBanner(event.target.checked)} />
          {t.stillBanner}
        </label>}
      </section>}
    </div>
  )
}

function StoreSearch({ query, onSearch }: { query: string; onSearch: (query: string) => void }) {
  const t = copy[usePreferences().locale]
  const input = useRef<HTMLInputElement>(null)
  const [draft, setDraft] = useState({ query, text: query })
  if (draft.query !== query) setDraft({ query, text: query })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSearch(draft.text.trim())
  }

  function clear() {
    setDraft({ query, text: '' })
    input.current?.focus()
    if (query) onSearch('')
  }

  return (
    <form className="store-search" role="search" onSubmit={submit}>
      <div className="search-field field-shell">
        <Search className="search-icon" size={20} strokeWidth={1.8} aria-hidden="true" />
        <input ref={input} type="search" aria-label={t.search} value={draft.text} onChange={(event) => setDraft({ query, text: event.target.value })}
          placeholder={t.searchPlaceholder} maxLength={150} dir={draft.text ? 'auto' : undefined} />
        {draft.text && <button className="search-clear" type="button" aria-label={t.clearSearch} onClick={clear}>
          <X size={18} strokeWidth={1.8} aria-hidden="true" />
        </button>}
      </div>
      <button className="search-submit" type="submit">{t.searchButton}</button>
    </form>
  )
}

export function Header() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const location = useLocation()
  const status = useOperatingStatus()
  const session = useSession()
  const signedIn = !isPrototype && session.status === 'active'
  const staff = useStaffCapabilities(locale, signedIn)
  const showStaffPortal = signedIn && staff.isSuccess && staff.data.grants.length > 0
  const { setEntry } = useContext(StaffEntryContext)
  const client = useQueryClient()
  const navigate = useNavigate()
  const [verifyStaff, setVerifyStaff] = useState(false)
  const staffTrigger = useRef<HTMLButtonElement>(null)
  const enterStaff = useCallback(async (_proof: string | undefined, signal: AbortSignal) => {
    const entry = await prepareStaffEntry(locale, session.version, signal)
    return () => {
      checkEntry(entry, signal)
      client.setQueryData(['staff-capabilities', entry.version], entry.access)
      setEntry(entry)
      void navigate(entry.destination)
    }
  }, [client, locale, navigate, session.version, setEntry])
  const onCatalog = location.pathname === '/equipment'
  const params = new URLSearchParams(location.search)
  const query = onCatalog ? params.get('q') ?? '' : ''

  function search(text: string) {
    if (!onCatalog) {
      void navigate(`/equipment${queryString({ ...dateParams(params), q: text })}`)
      return
    }
    params.delete('page')
    if (text) params.set('q', text)
    else params.delete('q')
    void navigate({ pathname: '/equipment', search: params.toString() })
  }

  return (
    <header className="site-header">
      <div className="wrap header-inner">
        <Logo id="site-home-link" />
        <StoreSearch query={query} onSearch={search} />
        <div className="header-tools" role="group" aria-label={t.headerTools}>
          {!isPrototype && <NavLink className="header-tool header-tool-assistant" to="/assistant"
            aria-label={t.assistantName} title={t.headerAssistant}>
            <span className="header-tool-message" aria-hidden="true">
              <MessageCircle size={25} strokeWidth={1.65} />
              <Sparkle size={12} strokeWidth={1.6} />
            </span>
          </NavLink>}
          <CartLink />
          <AccountPreferences key={location.pathname} />
          {showStaffPortal && <PortalSwitchButton ref={staffTrigger} direction="enter" className="header-staff-link"
            label={t.staffPortal} shortLabel={t.staffPortalShort} aria-haspopup="dialog" onClick={() => setVerifyStaff(true)} />}
        </div>
        {verifyStaff && <StaffVerificationDialog onCancel={() => {
          setVerifyStaff(false)
          requestAnimationFrame(() => staffTrigger.current?.focus({ preventScroll: true }))
        }}
          onVerified={enterStaff} />}
      </div>
      <div className="navigation-bar">
        <div className="wrap header-navigation">
          <nav className="main-nav" aria-label={t.navigation}>
            <NavLink to="/equipment" end={location.pathname === '/equipment/compare'}>{t.catalog}</NavLink>
            <NavLink to="/categories">{t.sectors}</NavLink>
            <NavLink to="/packages">{t.packages}</NavLink>
            <NavLink to="/info">{t.information}</NavLink>
          </nav>
          <div className="navigation-aside">
            {(isPrototype || status.isPending || status.data?.rentals_enabled === false) && (
              <span className="header-status">
                {(isPrototype || status.data?.rentals_enabled === false) && <><span aria-hidden="true" />{isPrototype ? t.prototype : t.closed}</>}
              </span>
            )}
            <NavLink className="pickup-link" to="/pickup"><MapPin size={16} aria-hidden="true" />{t.pickupInfo}</NavLink>
            <CompareLink />
          </div>
        </div>
      </div>
    </header>
  )
}
