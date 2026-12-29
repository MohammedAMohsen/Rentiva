import { useRef, useState } from 'react'
import { CheckCircle2, Plus, Trash2 } from 'lucide-react'
import { assertSessionVersion, sessionRequest, useSession } from '../account/session'
import { BookingPagination, BookingTime } from '../booking/ui'
import { localText, useCatalog, useRead, type Page } from '../catalog/api'
import { usePreferences } from '../preferences'
import type { EquipmentPackage } from '../rental/api'
import { jsonBody, RequestError } from '../requests'

type Line = { label: string; model?: string; package?: string; package_version?: number; quantity: number }
type Receipt = { quote_id: string; expires_at: string }

function EquipmentPicker({ add }: { add: (line: Line) => void }) {
  const { locale } = usePreferences()
  const ar = locale === 'ar'
  const [packs, toggle] = useState(false)
  const [q, search] = useState('')
  const [page, setPage] = useState(1)
  const models = useCatalog({ q: q || undefined, page: String(page) })
  const kits = useRead<Page<EquipmentPackage>>('catalog/packages/?page=' + page, packs)
  const result = packs ? kits : models
  return <>
    <div className="ops-tools">
      <button type="button" aria-pressed={!packs} onClick={() => { toggle(false); setPage(1) }}>{ar ? 'معدات' : 'Equipment'}</button>
      <button type="button" aria-pressed={packs} onClick={() => { toggle(true); setPage(1) }}>{ar ? 'حزم' : 'Packages'}</button>
    </div>
    {!packs && <input type="search" aria-label={ar ? 'بحث المعدات' : 'Equipment search'} placeholder={ar ? 'ابحث باسم المعدّة' : 'Search equipment'}
      value={q} onChange={e => { search(e.target.value); setPage(1) }} />}
    {result.isError ? <button type="button" onClick={() => void result.refetch()}>{ar ? 'أعد المحاولة' : 'Retry'}</button>
      : !result.data ? <p role="status">…</p> : <>
        {!result.data.count && <p>{ar ? 'لا نتائج' : 'No results'}</p>}
        {result.data.results.map(item => {
          const line = 'current_version' in item
            ? { package: item.slug, package_version: item.current_version.version, label: localText(item.current_version.labels, locale) }
            : { model: item.slug, label: localText(item.names, locale) }
          return <button className="ops-choice" type="button" key={item.slug} onClick={() => add({ ...line, quantity: 1 })}>
            <Plus size={17} /><bdi>{line.label}</bdi>
          </button>
        })}
        <BookingPagination page={page} onPage={setPage} next={result.data.next} previous={result.data.previous} />
      </>}
  </>
}

export default function PhoneQuote({ zone }: { zone: string }) {
  const { locale } = usePreferences()
  const ar = locale === 'ar'
  const { version } = useSession()
  const [lines, update] = useState<Line[]>([])
  const [org, setOrg] = useState(false)
  const [review, setReview] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [receipt, setReceipt] = useState<Receipt>()
  const busy = useRef(false)
  function add(line: Line) {
    const same = (item: Line) => item.model === line.model && item.package === line.package
    setReview(false)
    update(old => old.some(same) ? old.map(item => same(item) ? { ...item, quantity: item.quantity + 1 } : item) : [...old, line])
  }
  if (receipt) return <div className="ops-card" role="status">
    <CheckCircle2 /><h2>{ar ? 'العرض بانتظار مراجعة العميل' : 'Awaiting customer review'}</h2>
    <bdi>{receipt.quote_id}</bdi>
    <p>{ar ? 'صالح حتى' : 'Expires'} <BookingTime value={receipt.expires_at} zone={zone} /></p>
    <p>{ar ? 'اطلب من العميل فتح «عروض الأسعار» في حسابه لمراجعة المبلغ والضمان وتأكيد الحجز.' : 'Ask the customer to open Quotes in their account, review rent and deposit, and confirm.'}</p>
    <button onClick={() => { update([]); setOrg(false); setReceipt(undefined) }}>{ar ? 'عرض جديد' : 'New quote'}</button>
  </div>
  return <form autoComplete="off" onChange={() => { setReview(false); setError('') }} onSubmit={async event => {
    event.preventDefault()
    if (busy.current || !lines.length) return
    const data = new FormData(event.currentTarget)
    const customer = Number(data.get('customer'))
    if (!Number.isSafeInteger(customer) || customer < 1) {
      setError(ar ? 'تحقق من رقم العميل' : 'Check customer ID')
      return
    }
    if (String(data.get('start')) > String(data.get('end'))) {
      setError(ar ? 'يجب أن يكون الإرجاع في يوم الاستلام أو بعده.' : 'Return must be on or after pickup.')
      return
    }
    if (!review) {
      setReview(true)
      return
    }
    busy.current = true
    setPending(true)
    setError('')
    try {
      const result = await sessionRequest<Receipt>('staff/quotes/', locale, jsonBody('POST', {
        customer_id: customer, start_date: data.get('start'), end_date: data.get('end'),
        agreement: org ? { kind: 'organization', organization_name: data.get('organization') } : { kind: 'personal' },
        lines: lines.map(line => ({ model: line.model, package: line.package, package_version: line.package_version, quantity: line.quantity })),
      }))
      assertSessionVersion(version)
      setReview(false)
      setReceipt(result)
    } catch (err) {
      setError(err instanceof RequestError && err.status >= 400 && err.status < 500
        ? (ar ? 'تعذّر إصدار العرض. تحقق من رقم العميل وبيانات حسابه والفترة وتوافر الكميات والصلاحية.' : 'Quote rejected. Check customer ID, profile, dates, availability and permissions.')
        : (ar ? 'لم يصل تأكيد الإصدار. تحقق مع العميل من عروضه قبل إعادة الإرسال.' : 'Receipt missing. Check Quotes with the customer before resending.'))
    } finally {
      busy.current = false
      setPending(false)
    }
  }}>
    <fieldset className="ops-form" disabled={pending}>
      <section className="ops-card">
        <h2>{ar ? 'بيانات التأجير' : 'Rental details'}</h2>
        <label>{ar ? 'رقم حساب العميل' : 'Customer ID'}<input name="customer" required inputMode="numeric" pattern="[0-9]+" /></label>
        <label><input type="checkbox" checked={org} onChange={e => setOrg(e.target.checked)} /> {ar ? 'تأجير لمؤسسة' : 'Organization rental'}</label>
        {org && <label>{ar ? 'اسم المؤسسة' : 'Organization name'}<input required name="organization" maxLength={200} /></label>}
        <label>{ar ? 'تاريخ الاستلام' : 'Pickup date'}<input type="date" name="start" required /></label>
        <label>{ar ? 'تاريخ الإرجاع' : 'Return date'}<input type="date" name="end" required /></label>
        {lines.map((line, i) => <div className="ops-line" key={line.model ?? line.package}>
          <bdi>{line.label}</bdi>
          <input aria-label={(ar ? 'كمية ' : 'Quantity ') + line.label} type="number" min="1" required value={line.quantity || ''}
            onChange={e => update(lines.map((item, index) => index === i ? { ...item, quantity: Number(e.target.value) } : item))} />
          <button type="button" aria-label={(ar ? 'حذف ' : 'Remove ') + line.label} onClick={() => { setReview(false); update(lines.filter(item => item !== line)) }}><Trash2 size={17} /></button>
        </div>)}
        <p>{ar ? 'يستخدم العرض بيانات التواصل من حساب العميل. يراجع العميل التكلفة ويؤكد الحجز بنفسه.' : 'Uses the customer’s saved contact. The customer reviews costs and confirms the booking.'}</p>
        {review && <p role="status" className="ops-risk">{ar ? 'اقرأ رقم الحساب والفترة والكميات للعميل وتأكد من حفظ هاتفه قبل الإصدار.' : 'Read the account ID, dates and quantities back to the customer and check their saved phone before issuing.'}</p>}
        <button className="ops-submit" disabled={!lines.length}>{pending ? '…' : !review ? (ar ? 'مراجعة العرض' : 'Review quote') : ar ? 'إصدار عرض للعميل' : 'Issue quote'}</button>
        {error && <p className="ops-risk" role="alert">{error}</p>}
      </section>
      <section className="ops-card"><h2>{ar ? 'إضافة إلى العرض' : 'Add to quote'}</h2><EquipmentPicker add={add} /></section>
    </fieldset>
  </form>
}
