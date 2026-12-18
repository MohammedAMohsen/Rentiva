import { lazy, Suspense, useLayoutEffect, useRef, useState } from 'react'
import type { ComponentType } from 'react'
import { ArrowUpRight } from 'lucide-react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { copy } from './copy'
import { Preferences, readLocale, readTheme, usePreferences } from './preferences'
import { FetchState } from './catalog/ui'
import Home from './routes/Home'
import { AccountPreferences, Header, Logo } from './Header'
import PageMeta from './PageMeta'
import { ComparisonProvider } from './discovery/selection'
import { BackToTop, PublicFooterLinks } from './content/summary'
import { contentCopy } from './content/copy'
import AssistantWidget from './rental/AssistantWidget'
import type { AssistantChatProps } from './rental/AssistantWidget'
import { useProfile, useProfileEdit } from './account/api'
import { accountCopy } from './account/copy'
import { useSession } from './account/session'
import { FeedbackProvider } from './feedback'
import LoadingState from './LoadingState'
import './account/account.css'

const Catalog = lazy(() => import('./routes/Catalog'))
const Detail = lazy(() => import('./routes/Detail'))
const Directory = lazy(() => import('./routes/Directory'))
const Compare = lazy(() => import('./routes/Compare'))
const Packages = lazy(() => import('./routes/Packages'))
const Cart = lazy(() => import('./rental/CartPage'))
const PackageDetail = lazy(() => import('./routes/Packages').then((module) => ({ default: module.PackageDetail })))
const ContentIndex = lazy(() => import('./routes/PublicInfo').then((module) => ({ default: module.ContentIndex })))
const ContentPage = lazy(() => import('./routes/PublicInfo').then((module) => ({ default: module.ContentPage })))
const EquipmentGuide = lazy(() => import('./routes/PublicInfo').then((module) => ({ default: module.EquipmentGuide })))
const Headquarters = lazy(() => import('./routes/PublicInfo').then((module) => ({ default: module.Headquarters })))
const RentalPolicy = lazy(() => import('./routes/PublicInfo').then((module) => ({ default: module.RentalPolicy })))
const AuthPage = lazy(() => import('./account/AuthPage'))
const ProfilePage = lazy(() => import('./account/ProfilePage'))
const authRoutes = ['login', 'register', 'forgot-password', 'resend-activation', 'activate', 'reset-password', 'confirm-email'] as const

type InitialRentalRoutes = {
  failedPath?: string
  cart?: ComponentType
  assistant?: ComponentType<AssistantChatProps>
  packages?: ComponentType
  packageDetail?: ComponentType
}

export async function initialRentalRoutes(pathname: string): Promise<InitialRentalRoutes> {
  const path = pathname.replace(/\/+$/, '')
  if (path === '/cart') return { cart: (await import('./rental/CartPage')).default }
  if (path === '/assistant') return { assistant: (await import('./rental/AssistantPage')).default }
  if (/^\/packages(?:\/[^/]+)?$/.test(path)) {
    const module = await import('./routes/Packages')
    return { packages: module.default, packageDetail: module.PackageDetail }
  }
  return {}
}

export function NotFound() {
  const t = copy[usePreferences().locale]
  return <div className="wrap not-found"><PageMeta title={t.notFound} noIndex /><h1>{t.notFound}</h1><p>{t.notFoundText}</p><Link className="button button-primary" to="/equipment">{t.browse}</Link></div>
}

function Storefront({ initial }: { initial: InitialRentalRoutes }) {
  const { locale } = usePreferences()
  const t = copy[locale]
  const { pathname, hash } = useLocation()
  const previousPath = useRef(pathname)
  const { version } = useSession()
  // Redeeming a mail link can invalidate the session before navigation.
  const mailLinkPage = /^\/(?:activate|reset-password|confirm-email)\/[^/]+\/[^/]+\/?$/.test(pathname)
  const authPage = /^\/(?:login|register|forgot-password|resend-activation)\/?$/.test(pathname) || mailLinkPage
  const CartRoute = initial.cart ?? Cart
  const PackagesRoute = initial.packages ?? Packages
  const PackageDetailRoute = initial.packageDetail ?? PackageDetail

  useLayoutEffect(() => {
    if (hash) {
      document.getElementById(hash.slice(1))?.scrollIntoView()
    } else if (previousPath.current !== pathname) {
      window.scrollTo(0, 0)
      document.getElementById('main-content')?.focus({ preventScroll: true })
    }
    previousPath.current = pathname
  }, [pathname, hash])

  return (
    <>
      <a href="#main-content" className="skip-link">{t.skip}</a>
      {authPage ? <header className="auth-header">
        <div className="wrap auth-header-inner">
          <Logo id="site-home-link" />
          <div className="auth-header-tools">
            <Link to="/equipment" className="auth-store-link">{accountCopy[locale].explore}<ArrowUpRight size={17} aria-hidden="true" /></Link>
            <AccountPreferences key={pathname} />
          </div>
        </div>
      </header> : <Header />}
      <main id="main-content" className={authPage ? 'auth-main' : undefined} tabIndex={-1}>
        <Suspense fallback={<div className={authPage ? 'wrap auth-wrap' : 'wrap inner-page'}>
          <LoadingState layout={authPage ? 'auth' : 'page'} />
        </div>}>
          {initial.failedPath === pathname ? (
            <div className="wrap"><FetchState error={new Error(t.loadError)} retry={() => window.location.reload()} /></div>
          ) : <Routes key={mailLinkPage ? pathname : version}>
            <Route path="/" element={<Home />} />
            <Route path="/equipment" element={<Catalog />} />
            <Route path="/equipment/compare" element={<Compare />} />
            <Route path="/equipment/:slug" element={<Detail />} />
            <Route path="/categories" element={<Directory />} />
            <Route path="/packages" element={<PackagesRoute />} />
            <Route path="/packages/:slug" element={<PackageDetailRoute />} />
            <Route path="/cart" element={<CartRoute />} />
            <Route path="/assistant" element={null} />
            <Route path="/info" element={<ContentIndex />} />
            <Route path="/info/:slug" element={<ContentPage />} />
            <Route path="/guides/:slug" element={<EquipmentGuide />} />
            <Route path="/pickup" element={<Headquarters />} />
            <Route path="/rental-policy" element={<RentalPolicy />} />
            {authRoutes.map((route) => <Route key={route}
              path={`/${route}${['activate', 'reset-password', 'confirm-email'].includes(route) ? '/:uid/:token' : ''}`}
              element={<AuthPage key={pathname} mode={route} />} />)}
            <Route path="/account" element={<ProfilePage panel="profile" />} />
            <Route path="/account/security" element={<ProfilePage panel="security" />} />
            <Route path="/account/preferences" element={<Navigate to="/account" replace />} />
            <Route path="*" element={<NotFound />} />
          </Routes>}
        </Suspense>
        <div hidden={authPage}>
          <AssistantWidget key={version} initialChat={initial.assistant} initialFailed={initial.failedPath === pathname} />
        </div>
      </main>
      {authPage ? <footer className="wrap auth-footer"><span>Rentiva</span><Link to="/rental-policy">{contentCopy[locale].policy}</Link></footer>
        : <footer className="site-footer">
        <div className="wrap footer-inner">
          <div className="footer-brand"><Logo /><p>{t.footer}</p></div>
          <PublicFooterLinks />
        </div>
      </footer>}
      <BackToTop />
    </>
  )
}

export function App({ initial }: { initial: InitialRentalRoutes }) {
  const [deviceLocale, setDeviceLocale] = useState(readLocale)
  const [deviceTheme, setDeviceTheme] = useState(readTheme)
  const { status } = useSession()
  const profile = useProfile(deviceLocale)
  const change = useProfileEdit(deviceLocale)
  const locale = (status === 'active' && profile.data?.preferred_language) || deviceLocale
  const theme = (status === 'active' && profile.data?.theme) || deviceTheme
  const pending = status === 'active' && (profile.isPending || change.isPending)
  const failed = status === 'active' && (profile.isError || change.isError)
  const [stillBanner, setStillBanner] = useState(() => localStorage.getItem('rentiva.stillBanner') === 'true')
  useLayoutEffect(() => {
    document.documentElement.lang = locale
    document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr'
  }, [locale])
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])
  useLayoutEffect(() => {
    localStorage.setItem('rentiva.stillBanner', String(stillBanner))
  }, [stillBanner])
  return <Preferences.Provider value={{
    locale, theme, stillBanner, setStillBanner, pending, failed,
    setLocale(value) {
      if (status === 'active') change.mutate({ preferred_language: value })
      else { localStorage.setItem('rentiva.locale', value); setDeviceLocale(value) }
    },
    setTheme(value) {
      if (status === 'active') change.mutate({ theme: value })
      else { localStorage.setItem('rentiva.theme', value); setDeviceTheme(value) }
    },
  }}><FeedbackProvider><ComparisonProvider><Storefront initial={initial} /></ComparisonProvider></FeedbackProvider></Preferences.Provider>
}
