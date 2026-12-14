import { useState } from 'react'
import { Link } from 'react-router-dom'
import { localText, queryString } from '../catalog/api'
import type { DateRange } from '../catalog/api'
import { DateForm } from '../catalog/ui'
import { copy } from '../copy'
import { discoveryCopy } from '../discovery/copy'
import { usePreferences } from '../preferences'
import { cartDates, useCart } from './api'
import type { PackageVersion } from './api'
import { rentalCopy } from './copy'
import { AssistantLink } from './links'
import { AddToCart } from './selection'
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
  const [selection, setSelection] = useState<{ dates: DateRange; quantity: number }>()
  const [draftBase, setDraftBase] = useState<Partial<DateRange>>()
  const [dirty, setDirty] = useState(false)
  const [excluded, setExcluded] = useState<string[]>([])
  const number = new Intl.NumberFormat(locale)
  const currentDates = selection?.dates ?? draftBase ?? initialDates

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
    <DateForm compact dates={currentDates} quantity={selection?.quantity ?? 1} onDirtyChange={(changed) => {
      if (changed && !selection && !draftBase) setDraftBase(currentDates)
      setDirty(changed)
    }} submitLabel={t.reviewDates}
      onSubmit={(dates, quantity = 1) => { setSelection({ dates, quantity }); setDirty(false) }} />
    {selection && !dirty && <AddToCart key={JSON.stringify([selection, excluded])} dates={selection.dates} label={t.addPackage}
      lines={[{ package: slug, package_version: version.version, quantity: selection.quantity, excluded_optional: excluded }]} />}
    <AssistantLink dates={currentDates} packageSlug={slug} />
  </section>
}
