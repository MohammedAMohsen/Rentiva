import { useEffect, useState } from 'react'
import { Combine } from 'lucide-react'
import { localText } from '../catalog/api'
import { FetchState } from '../catalog/ui'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { accountCopy } from '../account/copy'
import { StatusMessage } from '../feedback'
import { CartEditMessage, DateSpan } from './selection'
import { RentalError, useCart, useCartMerge } from './api'
import type { Cart, CartContents, CartMerge as Intent, MergeSelection } from './api'

function MergeForm({ cart, intent, locked, pending, onSave }: {
  cart: Cart; intent: Intent; locked: boolean; pending: boolean; onSave: (selection: MergeSelection) => void
}) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const g = copy[locale]
  const datesMatch = cart.start_date === intent.guest.start_date && cart.end_date === intent.guest.end_date
  const [period, setPeriod] = useState<MergeSelection['period'] | undefined>(datesMatch ? 'account' : undefined)
  const [discard, setDiscard] = useState<string[]>([])
  const all = [...cart.lines, ...intent.guest.lines]
  const keep = all.filter(({ id }) => !discard.includes(id)).map(({ id }) => id)
  const number = new Intl.NumberFormat(locale)
  const groups: { key: MergeSelection['period']; title: string; contents: CartContents }[] = [
    { key: 'account', title: t.accountCart, contents: cart },
    { key: 'guest', title: t.guestCart, contents: intent.guest },
  ]
  return <form className="merge-form" onSubmit={(event) => {
    event.preventDefault()
    if (period && !locked) {
      onSave({ revision: cart.revision, merge_id: intent.id, period, keep_lines: keep })
    }
  }}>
    <fieldset className="merge-carts" disabled={locked}>
      <legend className="sr-only">{t.reviewMerge}</legend>
      {groups.map(({ key, title, contents }) => <div className="merge-cart" key={key}>
        <h3>{title}</h3>
        <label className="merge-choice">
          <input type="radio" name="merge-period" checked={period === key} onChange={() => setPeriod(key)} required />
          {contents.start_date && contents.end_date
            ? <DateSpan start={contents.start_date} end={contents.end_date} /> : <span>{t.noPeriod}</span>}
        </label>
        <ul>
          {contents.lines.map((line) => {
            const label = (line.labels && localText(line.labels, locale)) || line.model || line.package
            const omitted = line.components?.filter(({ model }) => line.excluded_optional.includes(model))
            return <li key={line.id}><label className="merge-choice">
              <input type="checkbox" checked={!discard.includes(line.id)} onChange={(event) => setDiscard(event.target.checked
                ? discard.filter((id) => id !== line.id) : [...discard, line.id])} />
              <span><bdi>{label}</bdi> <bdi>× {number.format(line.quantity)}</bdi>
                {!!omitted?.length && <small className="muted">{omitted.map(({ names, model }) => (
                  <bdi key={model}>{(names && localText(names, locale)) || model}</bdi>
                ))}</small>}</span>
            </label></li>
          })}
        </ul>
      </div>)}
    </fieldset>
    {!keep.length && <p role="status">{t.mergeNone}</p>}
    <button className="button button-primary" type="submit" disabled={locked}>
      {pending ? g.loading : t.mergeConfirm}
    </button>
  </form>
}

export function CartMergeReview({ cart, locked }: { cart: Cart; locked: boolean }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState('')
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    if (!saved) return
    const timer = window.setTimeout(() => setSaved(false), 4000)
    return () => window.clearTimeout(timer)
  }, [saved])
  const merge = useCartMerge()
  const invalid = merge.error instanceof RentalError && merge.error.status === 400
  const read = useCart(page)
  const mergeCart = page === 1 ? cart : read.data
  const intents = mergeCart?.merges ?? []
  const intent = intents.find(({ id }) => id === selected) ?? intents[0]
  if (!cart.merge_count) return saved
    ? <div className="cart-merge-confirmation"><StatusMessage tone="success">{t.mergeSaved}</StatusMessage></div>
    : null

  return <section className="rental-surface cart-merge" aria-labelledby="merge-title">
    <div className="cart-period-head">
      <span className="cart-period-icon"><Combine size={21} aria-hidden="true" /></span>
      <div className="cart-period-caption"><h2 id="merge-title">{t.reviewMerge}</h2><p>{t.mergeIntro}</p></div>
    </div>
    {saved && <StatusMessage tone="success">{t.mergeSaved}</StatusMessage>}
    {invalid ? <StatusMessage tone="error">{t.mergeLimit}</StatusMessage> : merge.error && <CartEditMessage error={merge.error} />}
    {page > 1 && (read.isError || !mergeCart) && <FetchState error={read.error} retry={() => { void read.refetch() }} />}
    {intents.length > 1 && <label className="merge-select">{t.mergesRemaining}
      <select value={intent?.id} disabled={locked} onChange={(event) => { setSelected(event.target.value); setSaved(false) }}>
        {intents.map((option, index) => <option key={option.id} value={option.id}>
          {new Intl.NumberFormat(locale).format((page - 1) * 10 + index + 1)}
          {option.guest.start_date && ` · ${option.guest.start_date}`}
        </option>)}
      </select>
    </label>}
    {mergeCart && intent && <MergeForm key={`${intent.id}:${cart.revision}:${mergeCart.revision}`}
      cart={mergeCart} intent={intent} locked={locked || read.isError || mergeCart.revision !== cart.revision}
      pending={merge.isPending} onSave={(selection) => {
        setSaved(false)
        merge.mutate(selection, { onSuccess: () => {
          setSaved(true)
          setSelected('')
          setPage(1)
        } })
      }} />}
    <div className="merge-pages">
      {page > 1 && <button className="button button-secondary" type="button" disabled={locked}
        onClick={() => setPage(page - 1)}>{t.mergePrevious}</button>}
      {mergeCart?.next_merge_page && <button className="button button-secondary" type="button" disabled={locked}
        onClick={() => setPage(mergeCart.next_merge_page ?? 1)}>{t.mergeNext}</button>}
    </div>
  </section>
}
