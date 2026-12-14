import { useState } from 'react'
import { ShoppingCart } from 'lucide-react'
import type { DateRange } from '../catalog/api'
import { DateForm } from '../catalog/ui'
import { contentCopy } from '../content/copy'
import type { HeadquartersData } from '../content/api'
import { publicTime, publicTimeRange } from '../content/format'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import type { NewLine } from './api'
import { rentalCopy } from './copy'
import { AddToCart } from './selection'

export function AssistantCartSelection({ candidates, dates, hours }: {
  candidates: { line: NewLine; name: string }[]
  dates?: DateRange
  hours?: HeadquartersData['hours']
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const h = contentCopy[locale]
  const [quantities, setQuantities] = useState(() => candidates.map(({ line }) => String(line.quantity)))
  const [review, setReview] = useState<{ dates: DateRange; quantities: string[] }>()
  const [datesDirty, setDatesDirty] = useState(false)
  const dirty = datesDirty || quantities.some((value, index) => value !== review?.quantities[index])
  const pickupHours = hours && publicTimeRange(hours.pickup_start, hours.pickup_end, locale)
  const returnDue = hours?.return_due && publicTime(hours.return_due, locale)

  return <details className="chat-cart-selection">
    <summary className="button button-secondary"><ShoppingCart size={18} aria-hidden="true" />{t.apply}</summary>
    <div className="chat-rental-form">
      <DateForm dates={review?.dates ?? dates ?? {}} compact showDuration submitLabel={t.reviewDates}
        onDirtyChange={setDatesDirty} onSubmit={(dates) => {
          if (!quantities.every((value) => Number.isInteger(Number(value)) && Number(value) >= 1 && Number(value) <= 10000)) return
          setReview({ dates, quantities })
          setDatesDirty(false)
        }}>
        {candidates.map(({ line, name }, index) => <label className="date-field field-shell quantity-field"
          key={'model' in line ? line.model : line.package}>
          <span>{candidates.length === 1 && 'model' in line ? g.quantity : `${g.quantity} — ${name}`}</span>
          <input type="number" min="1" max="10000" step="1" required value={quantities[index]}
            onChange={(e) => {
              const value = e.target.value
              setQuantities((current) => current.map((quantity, entry) => entry === index ? value : quantity))
            }} />
        </label>)}
      </DateForm>
      {(pickupHours || returnDue) && <dl className="chat-rental-hours muted">
        {pickupHours && <div><dt>{h.pickupHours}</dt><dd><bdi>{pickupHours}</bdi></dd></div>}
        {returnDue && <div><dt>{h.returnDue}</dt><dd><bdi>{returnDue}</bdi></dd></div>}
        {hours?.timezone && <div><dt>{h.timeZone}</dt><dd><bdi>{hours.timezone}</bdi></dd></div>}
      </dl>}
      {review && <div hidden={dirty}>
        <AddToCart key={JSON.stringify(review)} dates={review.dates} label={t.add}
          lines={candidates.map(({ line }, index) => ({ ...line, quantity: Number(review.quantities[index]) }))} />
      </div>}
    </div>
  </details>
}
