import { ChevronDown, PackageOpen } from 'lucide-react'
import { Link } from 'react-router-dom'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { useCatalog, useRead, useSectors } from '../catalog/api'
import type { Page } from '../catalog/api'
import { EquipmentCard, FetchState, Forward, HowToRent, SectorTile } from '../catalog/ui'
import { PickupSummary } from '../content/summary'
import PageMeta from '../PageMeta'
import Hero from './Hero'
import { AssistantLink } from '../rental/links'
import './rental-faq.css'

function LoadingTiles({ type, label }: { type: 'sector' | 'equipment'; label: string }) {
  return (
    <div role="status">
      <span className="sr-only">{label}</span>
      <div className={`${type}-grid tile-skeletons`} aria-hidden="true">
        {[1, 2, 3, 4].map((key) => <div key={key} className={`${type === 'sector' ? 'sector-tile' : 'equipment-card'} tile-skeleton`}>
          {type === 'equipment' && <div className="equipment-image" />}
        </div>)}
      </div>
    </div>
  )
}

export default function Home() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const sectors = useSectors()
  const equipment = useCatalog({})
  const kits = useRead<Page<{ slug: string }>>('catalog/packages/')
  const questions = [
    { title: t.rentalDaysQuestion, answer: t.rentalDays },
    { title: t.pickupQuestion, answer: t.stepThreeText },
    { title: t.depositQuestion, answer: t.depositText },
  ]

  return (
    <div className="wrap home">
      <PageMeta title={t.heroLabel} description={t.heroText} />
      <Hero sectors={sectors.data} />

      <section id="sectors" className="home-section" aria-labelledby="sectors-heading">
        <div className="section-header">
          <h2 id="sectors-heading">{t.sectorHeading}</h2>
          <Link to="/categories" className="text-link">{t.browseDirectory}<Forward /></Link>
        </div>
        {sectors.isPending && <LoadingTiles type="sector" label={t.loading} />}
        {sectors.isError && <FetchState error={sectors.error} retry={() => { void sectors.refetch() }} />}
        {sectors.data?.length === 0 && <FetchState>{t.catalogEmptyCategories}</FetchState>}
        {sectors.data && sectors.data.length > 0 && <div className="sector-grid">
          {sectors.data.map((sector) => <SectorTile key={sector.slug} sector={sector} />)}
        </div>}
      </section>

      <section className="home-section featured" aria-labelledby="featured-heading">
        <div className="section-header"><h2 id="featured-heading">{t.featuredHeading}</h2><AssistantLink /></div>
        {equipment.isPending && <LoadingTiles type="equipment" label={t.loading} />}
        {equipment.isError && <FetchState error={equipment.error} retry={() => { void equipment.refetch() }} />}
        {equipment.data?.count === 0 && <FetchState>{t.empty}</FetchState>}
        {equipment.data && equipment.data.count > 0 && <><div className="equipment-grid featured-grid">
          {equipment.data.results.slice(0, 4).map((item) => <EquipmentCard item={item} key={item.slug}
            sector={sectors.data?.find((entry) => entry.slug === item.sector)} />)}
        </div><Link to="/equipment" className="button button-secondary all-gear">{t.allEquipment}<Forward /></Link></>}
      </section>

      {Boolean(kits.data?.count) && (
        <section className="home-section home-kit" aria-labelledby="home-kit-heading">
          <PackageOpen size={36} strokeWidth={1.5} aria-hidden="true" />
          <div><h2 id="home-kit-heading">{t.packages}</h2><p>{t.packageIntro}</p></div>
          <Link to="/packages" className="button button-secondary">{t.browsePackages}<Forward /></Link>
        </section>
      )}
      <HowToRent />
      <PickupSummary />
      <section id="rental-faq" className="home-section rental-faq" aria-labelledby="faq-heading">
        <h2 id="faq-heading">{t.rentalFaq}</h2>
        <div className="faq-questions">
          {questions.map(({ title, answer }) => <details className="disclosure disclosure-motion" name="rental-faq" key={title}>
            <summary><span>{title}</span><ChevronDown size={17} aria-hidden="true" /></summary>
            <div className="disclosure-content"><p>{answer}</p></div>
          </details>)}
        </div>
      </section>
    </div>
  )
}
