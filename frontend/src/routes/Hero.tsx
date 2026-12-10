import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { queryString } from '../catalog/api'
import type { Sector } from '../catalog/api'
import { Forward } from '../catalog/ui'

const scenes = ['photo', 'tools', 'outdoors', 'events', 'lighting'] as const
const sizes = '(max-width: 700px) calc(100vw - 28px), (max-width: 1200px) calc(100vw - 48px), 1160px'
const sceneTime = 6800

function source(index: number) {
  const scene = scenes[index]
  const path = `/campaign/${scene}`
  const portraitGear = scene === 'events' || scene === 'lighting'
  return {
    src: `${path}-1280.webp`, srcSet: `${path}-640.webp 640w, ${path}-1280.webp 1280w`, sizes,
    width: 1280, height: portraitGear ? 592 : 544, 'data-portrait-gear': portraitGear || undefined,
  }
}

export default function Hero({ sectors }: { sectors?: Sector[] }) {
  const { locale, stillBanner } = usePreferences()
  const t = copy[locale]
  const region = useRef<HTMLElement>(null)
  const [frame, setFrame] = useState<{ active: number; previous: number | null }>({ active: 0, previous: null })
  const [request, setRequest] = useState({ index: 0, manual: false })
  const [visible, setVisible] = useState(false)
  const [focused, setFocused] = useState(false)
  const [hovered, setHovered] = useState(false)
  const [reducedMotion, setReducedMotion] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  const canRotate = visible && !stillBanner && !reducedMotion && !focused && !hovered

  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.intersectionRatio >= .25), { threshold: .25 })
    if (region.current) observer.observe(region.current)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const motion = matchMedia('(prefers-reduced-motion: reduce)')
    function update(event: MediaQueryListEvent) { setReducedMotion(event.matches) }
    motion.addEventListener('change', update)
    return () => motion.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    if (!canRotate) return
    const timer = window.setInterval(() => {
      if (!document.hidden) setRequest((last) => ({ index: (last.index + 1) % scenes.length, manual: false }))
    }, sceneTime)
    return () => window.clearInterval(timer)
  }, [canRotate, frame.active])

  useEffect(() => {
    if (request.index === frame.active || (!request.manual && !canRotate)) return
    const image = new Image()
    const selected = source(request.index)
    image.sizes = selected.sizes
    image.srcset = selected.srcSet
    image.src = selected.src
    let current = true
    void image.decode().then(() => {
      if (current && (request.manual || !document.hidden)) {
        setFrame({ active: request.index, previous: frame.active })
      }
    }, () => { /* Keep the current scene if the next image cannot load. */ })
    return () => { current = false }
  }, [canRotate, frame.active, request])

  const scene = scenes[frame.active]
  const active = t.heroSlides[scene]
  const previous = !reducedMotion && frame.previous !== null ? t.heroSlides[scenes[frame.previous]] : null
  const sectorSlug = scene === 'lighting' ? 'photo' : scene
  const sector = sectors?.find((entry) => entry.slug === sectorSlug)
  const destination = `/equipment${queryString({ sector: sector?.slug })}`

  return (
    <section className="hero" ref={region} aria-labelledby="hero-heading"
      onPointerEnter={(event) => { if (event.pointerType === 'mouse') setHovered(true) }}
      onPointerLeave={() => setHovered(false)}
      onFocusCapture={() => setFocused(true)}
      onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false) }}>
      <div className="hero-media" aria-hidden="true">
        {!reducedMotion && frame.previous !== null && <img key={frame.previous} className="hero-image"
          {...source(frame.previous)} alt="" />}
        <img key={frame.active} className={previous ? 'hero-image hero-image-in' : 'hero-image'}
          {...source(frame.active)} fetchPriority={frame.previous === null ? 'high' : 'auto'} alt="" />
      </div>
      <div className="hero-content">
        {previous && <div className="hero-copy hero-copy-out" key={`out-${frame.previous}`} aria-hidden="true" inert>
          <p className="hero-label">{previous.label}</p>
          <p className="hero-title">{previous.title}</p>
          <p className="hero-text">{previous.text}</p>
          <span className="button button-primary">{previous.action}<Forward /></span>
        </div>}
        <div className={previous ? 'hero-copy hero-copy-in' : 'hero-copy'} key={frame.active}>
          <p className="hero-label">{active.label}</p>
          <h1 className="hero-title" id="hero-heading">{active.title}</h1>
          <p className="hero-text">{active.text}</p>
          <Link to={destination} className="button button-primary">{active.action}<Forward /></Link>
        </div>
      </div>
      <div className="hero-pagination" role="group" aria-label={t.heroScenesLabel}>
        {scenes.map((item, index) => <button key={item} type="button" className="hero-dot"
          aria-label={t.heroSlides[item].label} aria-pressed={index === frame.active}
          onClick={() => setRequest({ index, manual: true })}><span aria-hidden="true" /></button>)}
      </div>
    </section>
  )
}
