import { useEffect, useState } from 'react'
import { ArrowUp, MapPin } from 'lucide-react'
import { Link } from 'react-router-dom'
import { usePreferences } from '../preferences'
import { Forward } from '../catalog/ui'
import { useHeadquarters } from './api'
import { contentCopy } from './copy'
import { publicTimeRange } from './format'
import './summary.css'

export function PickupSummary() {
  const { locale } = usePreferences()
  const t = contentCopy[locale]
  const { data } = useHeadquarters()
  const address = data?.pickup_address?.trim()
  const hours = data && publicTimeRange(data.hours.pickup_start, data.hours.pickup_end, locale)
  if (!address && !hours) return null
  return (
    <section className="pickup-summary home-section" aria-labelledby="pickup-summary-title">
      <span className="pickup-summary-icon"><MapPin size={23} aria-hidden="true" /></span>
      <div>
        <h2 id="pickup-summary-title">{t.pickup}</h2>
        {address && <p><bdi>{address}</bdi></p>}
        {hours && <p>{t.pickupHours} <bdi>{hours}</bdi>{data?.hours.timezone && <> · <bdi>{data.hours.timezone}</bdi></>}</p>}
      </div>
      <Link className="button button-secondary" to="/pickup">{t.pickupLink}<Forward /></Link>
    </section>
  )
}

export function PublicFooterLinks() {
  const t = contentCopy[usePreferences().locale]
  return (
    <nav className="public-footer-links" aria-label={t.footerLinks}>
      <Link to="/pickup">{t.pickup}</Link>
      <Link to="/info">{t.info}</Link>
      <Link to="/rental-policy">{t.policy}</Link>
    </nav>
  )
}

export function BackToTop() {
  const t = contentCopy[usePreferences().locale]
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    function measure() {
      const threshold = Math.min(400, window.innerHeight * .55)
      const scrollable = document.documentElement.scrollHeight - window.innerHeight
      setVisible(scrollable >= threshold && window.scrollY >= threshold)
    }
    const resize = new ResizeObserver(measure)
    resize.observe(document.body)
    window.addEventListener('resize', measure)
    window.addEventListener('scroll', measure, { passive: true })
    measure()
    return () => {
      resize.disconnect()
      window.removeEventListener('resize', measure)
      window.removeEventListener('scroll', measure)
    }
  }, [])

  if (!visible) return null

  function scrollToTop() {
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    document.getElementById('site-home-link')?.focus({ preventScroll: true })
    window.scrollTo({ top: 0, behavior: reduceMotion ? 'instant' : 'smooth' })
  }

  return <button className="back-to-top" type="button" aria-label={t.backToTop} title={t.backToTop} onClick={scrollToTop}>
    <ArrowUp size={21} aria-hidden="true" />
  </button>
}
