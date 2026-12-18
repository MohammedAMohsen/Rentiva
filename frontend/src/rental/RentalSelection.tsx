import { useId, useRef, useState } from 'react'
import { CalendarDays, ChevronDown, ShieldCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import type { DateRange } from '../catalog/api'
import { DateForm } from '../catalog/ui'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { cartDates, cartRevision, useCart, useCartEdit } from './api'
import type { NewLine } from './api'
import { rentalCopy } from './copy'
import { AddToCart, CartEditMessage, DateSpan } from './selection'

export function RentalRates({ daily, deposit }: { daily: string | null; deposit: string | null }) {
  const t = copy[usePreferences().locale]
  return <>
    <div className="detail-price"><span className="rate-label">{t.dailyRate}</span>
      {daily ? <bdi className="amount" dir="ltr">{daily}</bdi> : <span>{t.priceOnRequest}</span>}
    </div>
    {deposit && <div className="deposit">
      <ShieldCheck size={21} aria-hidden="true" />
      <div><div className="deposit-title"><strong>{t.deposit}</strong><bdi className="amount" dir="ltr">{deposit}</bdi></div>
        <p>{t.depositText}</p></div>
    </div>}
  </>
}

export function RentalSelection({ line, dates, onDates, onQuantity, status, canAdd = true, savedQuantity, savePeriodToCart = false }: {
  line: NewLine; dates?: DateRange; onDates?: (dates?: DateRange) => void; onQuantity?: (quantity: number) => void
  status?: ReactNode | ((changed: boolean) => ReactNode); canAdd?: boolean; savedQuantity?: number; savePeriodToCart?: boolean
}) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const g = copy[locale]
  const cart = useCart()
  const periodEdit = useCartEdit()
  const inherited = cartDates(cart.data)
  const [period, setPeriod] = useState(dates)
  const [quantity, setQuantity] = useState(String(line.quantity))
  const [dirty, setDirty] = useState(false)
  const [editing, setEditing] = useState(false)
  const toggle = useRef<HTMLButtonElement>(null)
  const editorId = useId()
  const units = Number(quantity)
  const validQuantity = Number.isInteger(units) && units >= 1 && units <= 10000
  const effective = period ?? (inherited.start_date && inherited.end_date
    ? { start_date: inherited.start_date, end_date: inherited.end_date } : undefined)
  const changed = dirty || units !== line.quantity || effective?.start_date !== dates?.start_date
    || effective?.end_date !== dates?.end_date
  function choose(next?: DateRange) {
    function finish() {
      setPeriod(next)
      setDirty(false)
      setEditing(false)
      onDates?.(next)
      toggle.current?.focus()
    }

    if (!savePeriodToCart) {
      finish()
      return
    }
    if (!cart.data || cart.busy || periodEdit.isPending) return
    if (next?.start_date === inherited.start_date && next?.end_date === inherited.end_date) {
      finish()
      return
    }
    periodEdit.mutate({
      ...cartRevision(cart.data),
      ...(next ?? { start_date: null, end_date: null }),
    }, { onSuccess: finish })
  }
  const quantityControl = <label className="date-field field-shell quantity-field">
    <span>{g.quantity}</span>
    <input type="number" min="1" max="10000" step="1" required disabled={periodEdit.isPending} value={quantity} onChange={(event) => {
      setQuantity(event.target.value)
      if (event.target.validity.valid) onQuantity?.(Number(event.target.value))
    }} />
  </label>

  return <div className="rental-selection">
    <AddToCart dates={period} canAdd={canAdd && validQuantity && !dirty} quantityControl={quantityControl}
      savedQuantity={savedQuantity} label={'package' in line ? t.addPackage : t.add}
      lines={[{ ...line, quantity: units }]} />
    <div className="rental-period">
      <button type="button" className="rental-period-toggle" ref={toggle} aria-expanded={editing}
        aria-controls={editorId} onClick={() => {
          if (periodEdit.isPending) return
          if (editing) setDirty(false)
          periodEdit.reset()
          setEditing(!editing)
        }}>
        <CalendarDays size={18} aria-hidden="true" />
        <span className="rental-period-summary">
          <strong>{!period && effective ? t.currentDates : t.rentalDates}</strong>
          <span>{effective ? <DateSpan start={effective.start_date} end={effective.end_date} /> : t.optional}</span>
        </span>
        <ChevronDown size={17} aria-hidden="true" />
      </button>
      <div id={editorId} className="rental-period-editor" hidden={!editing}>
        {editing && <>
          <DateForm dates={effective ?? {}} compact secondarySubmit submitLabel={savePeriodToCart ? t.saveCartPeriod : t.usePeriod}
            disabled={savePeriodToCart && (!cart.data || cart.busy)} pending={periodEdit.isPending}
            onDirtyChange={setDirty} onSubmit={choose}>
            {(savePeriodToCart ? effective : period) && <button className="button button-secondary rental-period-clear" type="button"
              disabled={savePeriodToCart && (!cart.data || cart.busy)} onClick={() => choose()}>{t.clearDates}</button>}
          </DateForm>
          {periodEdit.error && <CartEditMessage error={periodEdit.error} />}
        </>}
      </div>
    </div>
    {!effective && !dirty && <p className="detail-help">{t.stockOnly}</p>}
    {typeof status === 'function' ? status(changed) : status}
  </div>
}
