import { lazy, Suspense, useLayoutEffect, useRef, useState } from 'react'
import { Monitor, Moon, Sun } from 'lucide-react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { copy } from './copy'
import { Preferences, readLocale, readTheme, themes, usePreferences } from './preferences'
import type { Theme } from './preferences'
import { isPrototype, useOperatingStatus } from './catalog/api'
import { FetchState } from './catalog/ui'
import Home from './routes/Home'

const Catalog = lazy(() => import('./routes/Catalog'))
const Detail = lazy(() => import('./routes/Detail'))

function Logo() {
  const { locale } = usePreferences()
  return (
    <Link to="/" className="wordmark" aria-label={`Rentiva — ${copy[locale].home}`}>
      <img className="wordmark-light" src="/brand/rentiva-logo-light.svg" width="144" height="45" alt="" />
      <img className="wordmark-dark" src="/brand/rentiva-logo-dark.svg" width="144" height="45" alt="" />
    </Link>
  )
}

function Header() {
  const { locale, theme, setLocale, setTheme } = usePreferences()
  const t = copy[locale]
  const Icon = { system: Monitor, light: Sun, dark: Moon }[theme]
  return (
    <header className="site-header">
      <div className="wrap header-inner">
        <Logo />
        <nav className="main-nav" aria-label={t.catalog}>
          <NavLink to="/" end>{t.home}</NavLink>
          <NavLink to="/equipment">{t.catalog}</NavLink>
          <Link to="/#how-it-works">{t.how}</Link>
        </nav>
        <div className="header-tools">
          <button className="control locale-button" onClick={() => setLocale(locale === 'ar' ? 'en' : 'ar')}
            aria-label={t.language} lang={locale === 'ar' ? 'en' : 'ar'}>
            {locale === 'ar' ? 'EN' : 'عربي'}
          </button>
          <label className="control theme-selector" title={`${t.preferences} · ${t[theme]}`}>
            <Icon aria-hidden="true" size={18} />
            <select value={theme} aria-label={t.preferences} onChange={(e) => setTheme(e.target.value as Theme)}>
              {themes.map((option) => <option key={option} value={option}>{t[option]}</option>)}
            </select>
          </label>
        </div>
      </div>
    </header>
  )
}

function Notice() {
  const status = useOperatingStatus()
  const t = copy[usePreferences().locale]
  if (!isPrototype && status.data?.rentals_enabled !== false) return null
  return <div className="notice"><div className="wrap notice-inner"><span aria-hidden="true" />{isPrototype ? t.prototype : t.closed}</div></div>
}

export function NotFound() {
  const t = copy[usePreferences().locale]
  return <div className="wrap not-found"><h1>{t.notFound}</h1><p>{t.notFoundText}</p><Link className="button button-primary" to="/equipment">{t.browse}</Link></div>
}

function Storefront() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const { pathname, hash } = useLocation()
  const previousPath = useRef(pathname)

  useLayoutEffect(() => {
    if (hash) {
      document.getElementById(hash.slice(1))?.scrollIntoView()
    } else if (previousPath.current !== pathname) {
      window.scrollTo(0, 0)
      document.getElementById('main-content')?.focus({ preventScroll: true })
    }
    previousPath.current = pathname
  }, [pathname, hash])

  useLayoutEffect(() => {
    document.title = pathname === '/' ? `Rentiva · ${t.heroLabel}` : `Rentiva · ${t.catalog}`
    document.querySelector('meta[name="description"]')?.setAttribute('content', t.heroText)
  }, [pathname, t])

  return (
    <>
      <a href="#main-content" className="skip-link">{t.skip}</a>
      <Header />
      <Notice />
      <main id="main-content" tabIndex={-1}>
        <Suspense fallback={<div className="wrap"><FetchState /></div>}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/equipment" element={<Catalog />} />
            <Route path="/equipment/:slug" element={<Detail />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </main>
      <footer className="site-footer"><div className="wrap footer-inner"><Logo /><p>{t.footer}</p><Link to="/#how-it-works" className="text-link">{t.how}</Link></div></footer>
    </>
  )
}

export function App() {
  const [locale, setLocale] = useState(readLocale)
  const [theme, setTheme] = useState(readTheme)
  useLayoutEffect(() => {
    document.documentElement.lang = locale
    document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr'
    localStorage.setItem('rentiva.locale', locale)
  }, [locale])
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('rentiva.theme', theme)
  }, [theme])
  return <Preferences.Provider value={{ locale, theme, setLocale, setTheme }}><Storefront /></Preferences.Provider>
}
