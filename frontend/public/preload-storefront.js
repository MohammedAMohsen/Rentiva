const path = window.location.pathname.replace(/\/+$/, '').toLowerCase()
const [, rootPath, section, , action] = path.split('/')
const rentalRoute = ['cart', 'assistant', 'packages'].includes(rootPath)
const route = path === '' ? 'home' : path === '/cart/checkout' || rootPath === 'checkout' ? 'checkout'
  : rootPath === 'account' && ['overview', 'bookings', 'quotes'].includes(section)
    ? action ? 'booking-change' : 'bookings' : rentalRoute ? rootPath : null
const bookingRoute = ['checkout', 'bookings', 'booking-change'].includes(route)
let locale = 'ar'
try {
  if (localStorage.getItem('rentiva.locale') === 'en') locale = 'en'
} catch {
  // The default language still works when storage is unavailable.
}
for (const font of document.querySelectorAll(`link[data-font-locale="${locale}"]`)) {
  if (bookingRoute) continue
  const bodyFont = font.hasAttribute('data-rental-font')
  if (rentalRoute || !bodyFont) font.removeAttribute('media')
}

if (route) {
  const assets = document.currentScript?.getAttribute(`data-${route}-assets`)?.split(' ') ?? []
  for (const url of assets) {
    const asset = document.createElement('link')
    asset.href = url
    asset.crossOrigin = 'anonymous'
    if (url.endsWith('.css')) {
      asset.rel = 'preload'
      asset.as = 'style'
    } else {
      asset.rel = 'modulepreload'
    }
    document.head.append(asset)
  }
}

if (window.location.pathname === '/') {
  const hero = document.createElement('link')
  hero.rel = 'preload'
  hero.as = 'image'
  hero.imageSrcset = '/campaign/photo-640.webp 640w, /campaign/photo-1280.webp 1280w'
  hero.imageSizes = '(max-width: 700px) calc(100vw - 28px), (max-width: 1200px) calc(100vw - 48px), 1160px'
  hero.fetchPriority = 'high'
  document.head.append(hero)
}
