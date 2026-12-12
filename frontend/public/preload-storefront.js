const rootPath = window.location.pathname.split('/')[1]
const rentalRoute = ['cart', 'assistant', 'packages'].includes(rootPath)
let locale = 'ar'
try {
  if (localStorage.getItem('rentiva.locale') === 'en') locale = 'en'
} catch {
  // The default language still works when storage is unavailable.
}
for (const font of document.querySelectorAll(`link[data-font-locale="${locale}"]`)) {
  if (rentalRoute || !font.hasAttribute('data-rental-font')) font.removeAttribute('media')
}

if (rentalRoute) {
  const assets = document.currentScript?.getAttribute(`data-${rootPath}-assets`)?.split(' ') ?? []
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
