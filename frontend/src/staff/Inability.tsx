import { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { assertSessionVersion, sessionRequest, useSession } from '../account/session'
import { useIdentityDetails } from '../account/api'
import { RequestError } from '../requests'
import { useBookingRefresh, type Difference } from '../booking/api'
import { BookingAmount } from '../booking/ui'
import { usePreferences } from '../preferences'
import { isUncertain, moneyPost } from '../wallet/api'

type Line = { line_key: string; label: string; quantity: number; essential: boolean }
type Result = { booking_id: string; revision: number; difference: Omit<Difference, 'agreement' | 'cancelled_days'> }
type Request = {
  revision: number
  quantities: { line_key: string; quantity: number }[]
  purpose_lost: boolean
  reason: string
}

export default function Inability({ id, revision, lines }: { id: string; revision: number; lines: Line[] }) {
  const { locale } = usePreferences()
  const ar = locale === 'ar'
  const { version } = useSession()
  const refresh = useBookingRefresh()
  const cache = useQueryClient()
  const [remaining, setRemaining] = useState<Record<string, string>>({})
  const [lost, setLost] = useState(false)
  const [review, setReview] = useState(false)
  const [pending, setPending] = useState(false)
  const [failure, setFailure] = useState('')
  const [receipt, setReceipt] = useState<Result>()
  const identity = useIdentityDetails(locale)
  const scope = identity.data ? 'rentiva.inability.' + identity.data.id + '.' + id + '.' + revision : ''
  const [attempt, setAttempt] = useState<{ key: string; scope: string; body?: Request }>()
  let saved: string | null
  try {
    saved = scope && sessionStorage.getItem(scope)
  } catch {
    saved = null
  }
  const key = saved && /^[a-f0-9-]{36}$/.test(saved) ? saved : undefined
  const [retry, setRetry] = useState(false)
  const busy = useRef(false)
  const amount = (line: Line) => Number(remaining[line.line_key] ?? line.quantity)
  const reduced = lines.filter(line => amount(line) < line.quantity)
  const essential = reduced.some(line => line.essential)
  const cancel = lines.every(line => amount(line) === 0) || reduced.some(line => line.essential && !amount(line)) || (essential && lost)

  async function apply(body?: Request) {
    if (busy.current || !scope || (!key && !body)) return
    busy.current = true
    setPending(true)
    setFailure('')
    const checking = !!key && !retry
    try {
      const requestKey = key ?? crypto.randomUUID()
      if (!key) {
        try {
          sessionStorage.setItem(scope, requestKey)
        } catch {
          setFailure(ar ? 'فعّل تخزين الجلسة لإتاحة التحقق عند الانقطاع.' : 'Enable session storage to support recovery.')
          return
        }
        setAttempt({ scope, key: requestKey, body })
      }
      const result = checking
        ? await sessionRequest<Result>('operations/' + requestKey + '/?action=company_inability', locale)
        : await moneyPost<Result>('staff/bookings/' + id + '/inability/', locale, body, requestKey)
      assertSessionVersion(version)
      if (result.booking_id !== id.toLowerCase() || result.difference.base_revision !== revision) throw Error()
      setReceipt(result)
      sessionStorage.removeItem(scope)
      void cache.invalidateQueries({ queryKey: ['money', version], refetchType: 'none' })
    } catch (error) {
      if (checking && error instanceof RequestError && error.status === 404) {
        setRetry(Boolean(attempt?.body && attempt.scope === scope && attempt.key === key))
        if (!attempt?.body) sessionStorage.removeItem(scope)
        setFailure(ar ? 'لم نجد نتيجة. أعد مراجعة الحجز قبل المحاولة.' : 'No result found. Review booking before retrying.')
        refresh()
      } else if (checking || isUncertain(error)) {
        setRetry(false)
        setFailure(ar ? 'تعذّر التحقق من النتيجة. راجع حالة الحجز قبل أي إجراء جديد.' : 'Outcome unknown. Check the booking before another change.')
      } else {
        sessionStorage.removeItem(scope)
        setAttempt(undefined)
        setRetry(false)
        setReview(false)
        setFailure(ar ? 'رُفض التغيير. تحقق من نسخة الحجز والكميات والصلاحية.' : 'Rejected. Check revision, quantities and permissions.')
      }
    } finally {
      busy.current = false
      setPending(false)
    }
  }

  if (receipt) return <section className="ops-card" role="status">
    <h2>{ar ? 'سُجّل التعذّر' : 'Change recorded'} · {receipt.revision}</h2>
    <p>{ar ? 'رصيد المحفظة المعاد' : 'Wallet credit'} <BookingAmount value={receipt.difference.wallet_credit_minor} unit={receipt.difference} /></p>
    <button onClick={refresh}>{ar ? 'تحديث الحجز' : 'Refresh booking'}</button>
  </section>

  return <details className="ops-card">
    <summary>{ar ? 'تعذّر توفير المعدات من جانب الشركة' : 'Company cannot supply equipment'}</summary>
    <form onChange={() => { setReview(false); setFailure('') }} onSubmit={event => {
      event.preventDefault()
      if (!reduced.length) return
      if (!review) {
        setReview(true)
        return
      }
      const data = new FormData(event.currentTarget)
      void apply({
        revision, reason: String(data.get('reason')).trim(), purpose_lost: essential && lost,
        quantities: reduced.map(line => ({ line_key: line.line_key, quantity: amount(line) })),
      })
    }}>
      <fieldset className="ops-adjust" disabled={pending || !!key || !scope}>
        <p>{ar ? 'أدخل الكمية التي يمكن توفيرها لكل بند. يُعاد المبلغ المستحق إلى المحفظة دون رسوم إلغاء.' : 'Enter the quantity still available per line. The customer receives wallet credit without cancellation fees.'}</p>
        {lines.map(line => <label key={line.line_key}>
          <bdi>{line.label}</bdi> · {ar ? 'من' : 'of'} {line.quantity}
          <input type="number" min="0" max={line.quantity} required value={remaining[line.line_key] ?? line.quantity}
            onChange={e => setRemaining({ ...remaining, [line.line_key]: e.target.value })} />
        </label>)}
        {essential && <label><input type="checkbox" checked={lost} onChange={e => setLost(e.target.checked)} />
          {ar ? 'تعذّر تحقيق الغرض من الحجز بسبب نقص عنصر أساسي' : 'An essential shortage defeats the rental purpose'}</label>}
        <label>{ar ? 'سبب التعذّر' : 'Reason'}<input name="reason" required pattern={String.raw`.*\S.*`} maxLength={500} /></label>
        {review && <strong role="alert" className="ops-risk">{cancel
          ? (ar ? 'سيُلغى الحجز بالكامل عند التأكيد.' : 'Confirming cancels the entire booking.')
          : (ar ? 'سيُعدّل الحجز وتُعاد قيمة النقص عند التأكيد.' : 'Confirming reduces the booking and refunds the difference.')}</strong>}
        <button disabled={!reduced.length}>{!review ? (ar ? 'مراجعة الكميات' : 'Review quantities')
          : cancel ? (ar ? 'تأكيد إلغاء الحجز بالكامل' : 'Confirm full cancellation') : (ar ? 'تأكيد التخفيض' : 'Confirm reduction')}</button>
      </fieldset>
    </form>
    {failure && <p role="alert">{failure}</p>}
    {identity.isError && <button onClick={() => void identity.refetch()}>{ar ? 'تحقق من الحساب' : 'Check account'}</button>}
    {key && !pending && <button onClick={() => void apply(attempt?.body)}>{retry ? (ar ? 'إعادة المحاولة نفسها' : 'Retry same change') : (ar ? 'تحقق من النتيجة' : 'Check result')}</button>}
  </details>
}
