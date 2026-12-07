import { ArrowDown, CalendarDays } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { queryString, useCatalog, useSectors } from '../catalog/api'
import { DateForm, EquipmentCard, FetchState, Forward, HowToRent, SectorTile } from '../catalog/ui'

export default function Home() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const navigate = useNavigate()
  const sectors = useSectors()
  const equipment = useCatalog({})
  return (
    <div className="wrap home">
      <section className="hero" aria-labelledby="hero-heading">
        <div className="hero-content">
          <p className="hero-label"><span />{t.heroLabel}</p>
          <h1 id="hero-heading">{t.heroFirst}<br /><em>{t.heroSecond}</em></h1>
          <p className="hero-text">{t.heroText}</p>
          <div className="hero-actions">
            <Link to="/equipment" className="button button-hero">{t.browse}<Forward /></Link>
            <a href="#sectors" className="hero-secondary">{t.sectors}<ArrowDown size={17} aria-hidden="true" /></a>
          </div>
        </div>
        <div className="hero-visual">
          <img src="/hero-1120.webp" srcSet="/hero-640.webp 640w, /hero-800.webp 800w, /hero-1120.webp 1120w"
            sizes="(max-width: 620px) calc(100vw - 32px), (max-width: 1250px) 52vw, 650px"
            width="1120" height="747" fetchPriority="high" alt={t.heroImage} />
        </div>
      </section>

      <section className="home-dates" aria-labelledby="when-heading">
        <div className="dates-heading"><span className="dates-icon"><CalendarDays size={22} aria-hidden="true" /></span>
          <div><h2 id="when-heading">{t.when}</h2><p>{t.rentalDays}</p></div>
        </div>
        <DateForm dates={{}} onSubmit={(dates) => navigate(`/equipment${queryString(dates)}`)} submitLabel={t.viewMatches} />
      </section>

      <section id="sectors" className="section-space" aria-labelledby="sectors-heading">
        <div className="section-header">
          <div><p className="eyebrow">{t.sectors}</p><h2 id="sectors-heading">{t.sectorHeading}</h2></div>
          <Link to="/equipment" className="text-link">{t.allEquipment}<Forward /></Link>
        </div>
        {sectors.isPending && <FetchState />}
        {sectors.isError && <FetchState error={sectors.error} retry={() => { void sectors.refetch() }} />}
        {sectors.data?.count === 0 && <FetchState>{t.empty}</FetchState>}
        {sectors.data && sectors.data.count > 0 && <div className="sector-grid">
          {sectors.data.results.map((sector) => <SectorTile key={sector.slug} sector={sector} />)}
        </div>}
      </section>

      <section className="section-space featured" aria-labelledby="featured-heading">
        <div className="section-header"><h2 id="featured-heading">{t.featuredHeading}</h2>
          <Link to="/equipment" className="text-link">{t.allEquipment}<Forward /></Link>
        </div>
        {equipment.isPending && <FetchState />}
        {equipment.isError && <FetchState error={equipment.error} retry={() => { void equipment.refetch() }} />}
        {equipment.data?.count === 0 && <FetchState>{t.empty}</FetchState>}
        {equipment.data && equipment.data.count > 0 && <div className="equipment-grid featured-grid">
          {equipment.data.results.slice(0, 4).map((item) => <EquipmentCard item={item} key={item.slug}
            sector={sectors.data?.results.find((entry) => entry.slug === item.sector)} />)}
        </div>}
      </section>
      <HowToRent />
    </div>
  )
}
