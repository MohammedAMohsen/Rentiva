import { lazy, Suspense, useLayoutEffect, useRef, useState } from 'react'
import type { ComponentType } from 'react'
import { Link, Route, Routes, useLocation } from 'react-router-dom'
import { copy } from './copy'
import { Preferences, readLocale, readTheme, usePreferences } from './preferences'
import { FetchState } from './catalog/ui'
import Home from './routes/Home'
import { Header, Logo } from './Header'
import PageMeta from './PageMeta'
import { ComparisonProvider } from './discovery/selection'
import { BackToTop, PublicFooterLinks } from './content/summary'
import AssistantWidget from './rental/AssistantWidget'
import type { AssistantChatProps } from './rental/AssistantWidget'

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
      <Header />
      <main id="main-content" tabIndex={-1}>
        <Suspense fallback={<div className="wrap"><FetchState /></div>}>
          {initial.failedPath === pathname ? (
            <div className="wrap"><FetchState error={new Error(t.loadError)} retry={() => window.location.reload()} /></div>
          ) : <Routes>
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
            <Route path="*" element={<NotFound />} />
          </Routes>}
        </Suspense>
        <AssistantWidget initialChat={initial.assistant} initialFailed={initial.failedPath === pathname} />
      </main>
      <footer className="site-footer">
        <div className="wrap footer-inner">
          <div className="footer-brand"><Logo /><p>{t.footer}</p></div>
          <PublicFooterLinks />
          <BackToTop />
        </div>
      </footer>
    </>
  )
}

export function App({ initial }: { initial: InitialRentalRoutes }) {
  const [locale, setLocale] = useState(readLocale)
  const [theme, setTheme] = useState(readTheme)
  const [stillBanner, setStillBanner] = useState(() => localStorage.getItem('rentiva.stillBanner') === 'true')
  useLayoutEffect(() => {
    document.documentElement.lang = locale
    document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr'
    localStorage.setItem('rentiva.locale', locale)
  }, [locale])
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('rentiva.theme', theme)
  }, [theme])
  useLayoutEffect(() => {
    localStorage.setItem('rentiva.stillBanner', String(stillBanner))
  }, [stillBanner])
  return <Preferences.Provider value={{ locale, theme, stillBanner, setLocale, setTheme, setStillBanner }}><ComparisonProvider><Storefront initial={initial} /></ComparisonProvider></Preferences.Provider>
}
