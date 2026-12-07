if (window.location.pathname === '/') {
  const hero = document.createElement('link')
  hero.rel = 'preload'
  hero.as = 'image'
  hero.imageSrcset = '/hero-640.webp 640w, /hero-800.webp 800w, /hero-1120.webp 1120w'
  hero.imageSizes = '(max-width: 620px) calc(100vw - 32px), (max-width: 1250px) 52vw, 650px'
  hero.fetchPriority = 'high'
  document.head.append(hero)
}
