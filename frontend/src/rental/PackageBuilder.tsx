import { useState } from 'react'
import { Link } from 'react-router-dom'
import { localText, queryString } from '../catalog/api'
import type { DateRange } from '../catalog/api'
import { copy } from '../copy'
import { discoveryCopy } from '../discovery/copy'
import { usePreferences } from '../preferences'
import { cartDates, useCart } from './api'
import type { PackageVersion } from './api'
import { rentalCopy } from './copy'
import { AssistantLink } from './links'
import { RentalSelection } from './RentalSelection'
import './rental.css'

export default function PackageBuilder({ slug, version, dates }: {
  slug: string; version: PackageVersion; dates: Partial<DateRange>
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const d = discoveryCopy[locale]
  const cart = useCart()
  const initialDates = dates.start_date ? dates : cartDates(cart.data)
  const [requestedDates, setRequestedDates] = useState<DateRange | undefined>(
    dates.start_date && dates.end_date ? { start_date: dates.start_date, end_date: dates.end_date } : undefined,
  )
  const [excluded, setExcluded] = useState<string[]>([])
  const number = new Intl.NumberFormat(locale)
  const currentDates = requestedDates ?? initialDates

  return <section className="rental-surface rental-stack" aria-labelledby="package-builder-heading">
    <h2 id="package-builder-heading">{g.customizePackage}</h2>
    <p className="muted">{t.packageHelp}</p>
    <ul className="rental-components">
      {version.components.map((component) => {
        const name = (component.names && localText(component.names, locale)) || component.model
        return <li className="rental-component-main" key={component.model}>
          {!component.essential && <label className="rental-checkbox"><input type="checkbox" aria-label={t.include(name)} checked={!excluded.includes(component.model)}
            onChange={(event) => setExcluded(event.target.checked
              ? excluded.filter((slug) => slug !== component.model) : [...excluded, component.model].sort())} /></label>}
          <Link to={`/equipment/${component.model}${queryString(currentDates)}`}><bdi>{name}</bdi></Link>
          <span className={`package-kind${component.essential ? ' package-kind-essential' : ''}`}>
            {component.essential ? d.essential : d.optional}
          </span>
          <span>{g.quantity} <bdi>{number.format(component.quantity)}</bdi></span>
        </li>
      })}
    </ul>
    <RentalSelection dates={requestedDates} onDates={setRequestedDates}
      line={{ package: slug, package_version: version.version, quantity: 1, excluded_optional: excluded }} />
    <AssistantLink dates={currentDates} packageSlug={slug} />
  </section>
}
