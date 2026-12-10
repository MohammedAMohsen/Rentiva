if (window.location.pathname === '/') {
  const hero = document.createElement('link')
  hero.rel = 'preload'
  hero.as = 'image'
  hero.imageSrcset = '/campaign/photo-640.webp 640w, /campaign/photo-1280.webp 1280w'
  hero.imageSizes = '(max-width: 700px) calc(100vw - 28px), (max-width: 1200px) calc(100vw - 48px), 1160px'
  hero.fetchPriority = 'high'
  document.head.append(hero)
}
