import { CalendarDays, CalendarCheck, ListChecks, PhoneCall, RefreshCw, AlertTriangle, ArrowUpRight, ArrowDownLeft } from 'lucide-react'
import { Link, NavLink, useParams, useSearchParams } from 'react-router-dom'
import { BookingState, BookingTime, BookingPagination, itemName } from '../booking/ui'
import type { Item } from '../booking/api'
import type { Page } from '../catalog/api'
import { useHeadquarters } from '../content/api'
import { usePreferences } from '../preferences'
import { useMoneyRead } from '../wallet/api'
import PageMeta from '../PageMeta'
import LoadingState from '../LoadingState'
import Inability from './Inability'
import PhoneQuote from './PhoneQuote'
import './operations.css'

export type Appointment = {
  booking_id: string
  revision: number
  pickup_at: string
  due_at: string
  state: string
  at_risk: boolean
}

type Detail = Omit<Appointment, 'at_risk'> & {
  recipient_name: string
  items: Item[]
  slots: { model_id: number; line_key: string; requires_pickup_id: boolean }[]
  prepared_at: string | null
}

function localDay(zone: string) {
  const parts = new Intl.DateTimeFormat('en', {
    timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date())
  return ['year', 'month', 'day'].map(key => parts.find(p => p.type === key)?.value).join('-')
}

function offset(day: string, n: number) {
  return new Date(Date.parse(day) + n * 86400000).toISOString().slice(0, 10)
}

function Period({ row, zone }: { row: Appointment | Detail; zone: string }) {
  const { locale } = usePreferences()
  const ar = locale === 'ar'
  return <div className="ops-period">
    <span><ArrowUpRight size={18} />{ar ? 'استلام' : 'Pickup'} <BookingTime value={row.pickup_at} zone={zone} /></span>
    <span><ArrowDownLeft size={18} />{ar ? 'إرجاع' : 'Return'} <BookingTime value={row.due_at} zone={zone} /></span>
  </div>
}

function Schedule({ zone, section }: { zone: string; section: string }) {
  const { locale } = usePreferences()
  const ar = locale === 'ar'
  const [params, set] = useSearchParams()
  const today = localDay(zone)
  const selected = params.get('day') || ''
  const day = /^\d{4}-\d{2}-\d{2}$/.test(selected) && Number.isFinite(Date.parse(selected)) &&
    selected >= '1000-01-08' && selected <= '9999-12-24' && offset(selected, 0) === selected ? selected : today
  const requested = Number(params.get('page'))
  const page = Number.isSafeInteger(requested) && requested > 0 ? requested : 1
  const calendar = section === 'calendar'
  const path = calendar ? 'staff/calendar/?start_date=' + day + '&end_date=' + day : 'staff/' + section + '/'
  const read = useMoneyRead<Page<Appointment>>(path + (calendar ? '&' : '?') + 'page=' + page, locale, true, 0)
  const format = new Intl.DateTimeFormat(locale, { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
  const choose = (value: string) => set({ day: value })
  return <>
    {calendar && <div className="ops-calendar">
      <div className="ops-tools">
        <input type="date" aria-label={ar ? 'التاريخ' : 'Date'} value={day} onChange={e => choose(e.target.value)} />
        <button onClick={() => choose(today)}>{ar ? 'اليوم' : 'Today'}</button>
      </div>
      <div className="ops-week">
        {Array.from({ length: 7 }, (_, i) => offset(day, i - 3)).map(date =>
          <button key={date} aria-pressed={date === day} onClick={() => choose(date)}>
            {format.format(new Date(date))}</button>)}
      </div>
    </div>}
    <div className="ops-tools">
      <strong aria-live="polite">{ar ? 'الحجوزات' : 'Bookings'} · {read.data?.count ?? '…'}</strong>
      <button disabled={read.isFetching} onClick={() => void read.refetch()}><RefreshCw size={16} />{ar ? 'تحديث' : 'Refresh'}</button>
    </div>
    {read.isError ? <p role="alert">{ar ? 'تعذّر تحميل الجدول. تحقق من الصلاحية وأعد المحاولة.' : 'Could not load schedule. Check access and retry.'}</p>
      : !read.data ? <LoadingState /> : <>
        {!read.data.results.length && <p className="ops-card">{ar ? 'لا توجد حجوزات في هذا الجدول.' : 'No bookings on this schedule.'}</p>}
        {read.data.results.map(row => <Link className="ops-card ops-row" key={row.booking_id} to={'/staff/bookings/' + row.booking_id}>
          <div><bdi dir="ltr">#{row.booking_id.slice(0, 8)}</bdi><BookingState state={row.state} /></div>
          <Period row={row} zone={zone} />
          {row.at_risk && <strong className="ops-risk"><AlertTriangle size={17} />{ar ? 'يحتاج متابعة' : 'At risk'}</strong>}
          <span>{ar ? 'التفاصيل' : 'Details'}{ar ? ' ←' : ' →'}</span>
        </Link>)}
        <BookingPagination {...read.data} page={page} onPage={n => set({ ...(calendar ? { day } : {}), page: String(n) })} />
      </>}
  </>
}

function BookingDetail({ id, zone }: { id: string; zone: string }) {
  const { locale } = usePreferences()
  const ar = locale === 'ar'
  const valid = /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(id)
  const read = useMoneyRead<Detail>('staff/bookings/' + id + '/', locale, valid)
  if (!valid || read.isError) return <p role="alert">{ar ? 'تعذّر فتح الحجز. تحقق من الرابط والصلاحية.' : 'Cannot open booking. Check link and permission.'}</p>
  if (!read.data) return <LoadingState />
  const row = read.data
  // Earlier agreement snapshots omit line keys. Only infer a line from an unambiguous model.
  const lines = row.items.flatMap(item => {
    const candidates = row.slots.filter(slot => slot.model_id === item.model_id && (!item.line_key || item.line_key === slot.line_key))
    const keys = new Set(candidates.map(slot => slot.line_key))
    if (keys.size !== 1 || candidates.length !== item.quantity) return []
    return [{ line_key: candidates[0].line_key, quantity: item.quantity, label: itemName(item, locale), essential: !!item.essential }]
  })
  const adjustable = lines.length && lines.length === row.items.length && new Set(lines.map(line => line.line_key)).size === lines.length
  return <article className="ops-card">
    <bdi>{row.booking_id}</bdi> <BookingState state={row.state} />
    <h2><bdi>{row.recipient_name}</bdi></h2>
    <Period row={row} zone={zone} />
    {row.slots.some(slot => slot.requires_pickup_id) && <p className="ops-risk">{ar ? 'يلزم التحقق من الهوية عند الاستلام' : 'ID check required at pickup'}</p>}
    {row.prepared_at && <p>{ar ? 'تم التجهيز' : 'Prepared'} <BookingTime value={row.prepared_at} zone={zone} /></p>}
    {row.items.map((item, index) => <p key={item.line_key ?? index}><bdi>{itemName(item, locale)}</bdi> × {item.quantity}</p>)}
    {Boolean(adjustable) && ['confirmed', 'preparing'].includes(row.state) &&
      <Inability key={row.revision} id={id} revision={row.revision} lines={lines} />}
  </article>
}

export default function Operations({ section = 'today' }: { section?: string }) {
  const { locale } = usePreferences()
  const ar = locale === 'ar'
  const { id } = useParams()
  const hq = useHeadquarters()
  const zone = hq.data?.hours.timezone
  const tabs = [
    { path: 'today', label: ar ? 'اليوم' : 'Today', Icon: CalendarCheck },
    { path: 'calendar', label: ar ? 'التقويم' : 'Calendar', Icon: CalendarDays },
    { path: 'bookings', label: ar ? 'الحجوزات' : 'Bookings', Icon: ListChecks },
    { path: 'quotes', label: ar ? 'عرض هاتفي' : 'Phone quote', Icon: PhoneCall },
  ]
  const title = id ? (ar ? 'تفاصيل الحجز' : 'Booking details') : tabs.find(t => t.path === section)?.label ?? ''
  return <section className="rv-width ops">
    <PageMeta title={title} noIndex />
    <div className="ops-head"><h1>{title}{section === 'today' && zone && <small>{new Intl.DateTimeFormat(locale, {
      weekday: 'long', day: 'numeric', month: 'long', timeZone: zone,
    }).format(new Date())}</small>}</h1><bdi>{ar ? 'توقيت المقر' : 'HQ time'} · {zone}</bdi></div>
    <nav aria-label={ar ? 'العمليات' : 'Operations'}>{tabs.map(({ path, label, Icon }) =>
      <NavLink key={path} to={'/staff/' + path}><Icon size={18} />{label}</NavLink>)}</nav>
    {hq.isError || (hq.data && !zone) ? <button onClick={() => void hq.refetch()}>{ar ? 'تعذّر تحديد توقيت المقر، أعد المحاولة' : 'HQ time unavailable. Retry'}</button>
      : !zone ? <LoadingState /> : id ? <BookingDetail id={id} zone={zone} />
        : section === 'quotes' ? <PhoneQuote zone={zone} /> : <Schedule section={section} zone={zone} />}
  </section>
}
