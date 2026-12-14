import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowLeft, Check, ChevronRight, Globe2, MapPin, Monitor, Moon, Palette, Search, Sparkles, Sun, UserRound, X } from 'lucide-react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { flushSync } from 'react-dom'
import { copy } from './copy'
import { dateParams, isPrototype, queryString, useOperatingStatus } from './catalog/api'
import { themes, usePreferences } from './preferences'
import type { Theme } from './preferences'
import { CompareLink } from './discovery/selection'
import { CartLink } from './rental/links'

export function Logo({ id }: { id?: string }) {
  const { locale } = usePreferences()
  return (
    <Link id={id} to="/" className="wordmark" aria-label={`Rentiva — ${copy[locale].home}`}>
      <img className="wordmark-light" src="/brand/rentiva-logo-light.svg" width="144" height="45" alt="" />
      <img className="wordmark-dark" src="/brand/rentiva-logo-dark.svg" width="144" height="45" alt="" />
    </Link>
  )
}

type PreferencePanel = 'main' | 'language' | 'appearance'
const themeIcons = { system: Monitor, light: Sun, dark: Moon }

function AccountPreferences() {
  const { locale, theme, stillBanner, setLocale, setTheme, setStillBanner } = usePreferences()
  const t = copy[locale]
  const [panel, setPanel] = useState<PreferencePanel | null>(null)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const back = useRef<HTMLButtonElement>(null)
  const first = useRef<HTMLButtonElement>(null)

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

  return (
    <div className="account-control" ref={root} onKeyDown={(event) => {
      if (event.key !== 'Escape' || !panel) return
      event.stopPropagation()
      if (panel === 'main') close()
      else setPanel('main')
    }} onBlur={(event) => {
      if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setPanel(null)
    }}>
      <button className="account-trigger" ref={trigger} type="button" aria-label={t.accountMenu}
        aria-expanded={panel !== null} aria-controls={panel ? 'account-panel' : undefined}
        onClick={() => setPanel(panel ? null : 'main')}>
        <UserRound size={22} strokeWidth={1.75} aria-hidden="true" />
      </button>
      {panel && <section id="account-panel" className="account-panel" aria-labelledby="account-panel-heading">
        <div className="account-panel-title">
          {panel !== 'main' && <button type="button" ref={back} className="icon-button back-icon" aria-label={t.previous}
            onClick={() => setPanel('main')}><ArrowLeft size={19} aria-hidden="true" /></button>}
          <h2 id="account-panel-heading">{panel === 'main' ? t.accountMenu : panel === 'language' ? t.languageName : t.preferences}</h2>
          <button type="button" className="icon-button close-preferences" aria-label={t.close} onClick={close}>
            <X size={19} aria-hidden="true" />
          </button>
        </div>
        {panel === 'main' && preferences.map(({ key, Icon, title, value }, index) => (
          <button className="preference-row" type="button" key={key} ref={index === 0 ? first : undefined} onClick={() => setPanel(key)}>
            <span className="preference-icon"><Icon size={19} aria-hidden="true" /></span>
            <span className="preference-label"><strong>{title}</strong><small>{value}</small></span>
            <ChevronRight className="forward" size={17} aria-hidden="true" />
          </button>
        ))}
        {panel === 'language' && <fieldset className="preference-options">
          <legend className="sr-only">{t.languageName}</legend>
          {(['ar', 'en'] as const).map((value) => <label className="preference-row" key={value}>
            <input type="radio" name="locale" value={value} checked={locale === value} onChange={() => setLocale(value)} />
            <strong lang={value}>{value === 'ar' ? 'العربية' : 'English'}</strong>
            {locale === value && <Check size={19} className="selection-check" aria-hidden="true" />}
          </label>)}
        </fieldset>}
        {panel === 'appearance' && <fieldset className="preference-options">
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
  const t = copy[usePreferences().locale]
  const location = useLocation()
  const status = useOperatingStatus()
  const navigate = useNavigate()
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
        <div className="header-tools">
          {!isPrototype && <NavLink className="account-trigger header-assistant" to="/assistant"
            aria-label={t.assistantName} title={t.assistantName}>
            <Sparkles size={21} strokeWidth={1.75} aria-hidden="true" />
          </NavLink>}
          <CartLink />
          <AccountPreferences key={location.pathname} />
        </div>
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
