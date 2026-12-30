import { useState } from 'react'
import type { ReactNode } from 'react'
import StaffNavigation from '../staff/StaffNavigation'
import { ArrowUpRight, ChevronDown, Info, ListFilter, ReceiptText, WalletCards } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { AccountField, fields } from '../account/forms'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import { RequestError } from '../requests'
import { moneyPost, parseMoney, refundWrite, useMoneyPage, useMoneyRead } from './api'
import type { Refund, RefundAction, Source, StaffDestinationReview, StaffDestinationReviewDetail, StaffRefundDetail, StaffRefundPart, StaffTopup, Topup, TopupCorrectionPreview } from './api'
import {
  AmountField, Confirmation, FormStatus, Money, MoneyFrame, Pagination, ProofViewer, ReadState, ReceivingAccount, ReferenceField,
  State, SubmitButton, TransactionLink, useConfirmationFocus, useFinancialAction, useMoneyCopy,
} from './ui'
import { RefundSummary, TopupSummary } from './WalletPage'

type Queue = 'topups' | 'refunds' | 'sources'
const base = '/staff/finance'
const topupStates = ['submitted', 'needs_matching', 'matched', 'approved', 'rejected', 'corrected'] as const

const financeTabs = (t: ReturnType<typeof useMoneyCopy>) => [
  { to: base, label: t.topups, icon: ReceiptText, end: true },
  { to: `${base}/refunds`, label: t.refunds, icon: ArrowUpRight },
  { to: `${base}/sources`, label: t.sources, icon: WalletCards },
]

function QueueBar({ children }: { children?: ReactNode }) {
  const t = useMoneyCopy()
  return <div className="rv-queue-bar">
    <StaffNavigation title={t.finance} items={financeTabs(t)} secondary />
    {children}
  </div>
}

export default function FinancePage({ queue = 'topups' }: { queue?: Queue }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  return <MoneyFrame title={t.finance} intro={t.financeIntro} finance portalHeading className="rv-content">
    {import.meta.env.VITE_RENTIVA_FINANCE_PREVIEW &&
      <div className="rv-preview" role="status"><Info size={17} aria-hidden="true" />
        {locale === 'ar' ? 'معاينة محلية ببيانات تجريبية. لا تستخدم أموالًا أو إثباتات حقيقية.'
          : 'Local preview with test data. Do not use real funds or transfer evidence.'}
      </div>}
    {queue === 'sources' ? <div className="money-stack">
      <div className="rv-sheet"><QueueBar /></div>
      <SourceQueue />
    </div> : <CaseQueue key={queue} queue={queue} />}
  </MoneyFrame>
}

function CaseQueue({ queue }: { queue: 'topups' | 'refunds' }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const [page, change] = useState(1)
  const [state, setState] = useState('')
  const date = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long', year: 'numeric' })
  const clock = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
  const suffix = queue === 'topups' && state ? `?state=${state}` : ''
  const list = useMoneyPage<Topup | Refund>(`staff/${queue}/${suffix}`, locale, page)
  return <section className="rv-sheet" aria-label={t[queue]}>
    <QueueBar>
      {queue === 'topups' && <label className="rv-filter">
        <ListFilter size={16} aria-hidden="true" />
        <select aria-label={t.status} value={state} onChange={e => { setState(e.target.value); change(1) }}>
          <option value="">{t.all}</option>
          {topupStates.map(value => <option key={value} value={value}>{t.states[value]}</option>)}
        </select>
        <ChevronDown size={16} aria-hidden="true" />
      </label>}
    </QueueBar>
    {queue === 'refunds' && <div className="rv-reviews"><StaffDestinationReviewQueue /></div>}
    {list.isError || !list.data ? <div className="rv-padding">
      <ReadState error={list.error} retry={() => void list.refetch()} />
    </div> : <>
      {!list.data.results.length ? <p className="rv-padding money-empty">{t.empty}</p> :
        <table className="rv-table" aria-label={t[queue]}>
          <thead><tr>
            <th scope="col">{queue === 'topups' ? t.reference : t.activity}</th>
            <th scope="col">{locale === 'ar' ? 'التاريخ والوقت' : 'Date & time'}</th>
            <th scope="col">{t.amount}</th>
            <th scope="col">{t.status}</th>
          </tr></thead>
          <tbody>{list.data.results.map(item =>
            <tr key={item.id}>
              <th scope="row"><Link to={`${base}/${queue}/${item.id}`}>
                {'submitted_reference' in item ? <bdi>{item.submitted_reference || item.id}</bdi>
                  : <>{t.withdraw} <bdi>{item.id.slice(0, 8)}</bdi></>}
              </Link></th>
              <td><time dateTime={item.created_at}>
                {date.format(new Date(item.created_at))} · <bdi>{clock.format(new Date(item.created_at))}</bdi>
              </time></td>
              <td><Money compactUnit value={'requested_minor' in item ? item.verified_minor ?? item.requested_minor : item.amount_minor} unit={item} /></td>
              <td data-status={item.state}><State value={item.state} /></td>
            </tr>)}</tbody>
        </table>}
      <Pagination page={page} change={change} data={list.data} />
    </>}
  </section>
}


function StaffDestinationReviewQueue() {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const [page, change] = useState(1)
  const list = useMoneyPage<StaffDestinationReview>('staff/refund-destination-reviews/', locale, page)
  if (list.error instanceof RequestError && list.error.code === 'refund_channel_unavailable') return null
  if (page > 1 && list.error instanceof RequestError && list.error.status === 404) {
    return <ReadState error={list.error} retry={() => change(1)} />
  }
  if (list.isError || !list.data) return <ReadState error={list.error} retry={() => void list.refetch()} />
  return <section className="money-card" aria-label={t.destinationReviews}>
    <h2>{t.destinationReviews}</h2>
    {!list.data.results.length && <p className="money-empty">{t.empty}</p>}
    {list.data.results.map((review) => <TransactionLink key={review.id}
      to={`${base}/refunds/reviews/${review.id}`} label={<bdi>{review.customer_email}</bdi>}
      value={review.amount_minor} unit={review} state={review.state} date={review.created_at} />)}
    <Pagination page={page} change={change} data={list.data} />
  </section>
}

export function FinanceDestinationReviewPage() {
  const t = useMoneyCopy()
  const { id = '' } = useParams()
  return <MoneyFrame title={t.destinationReview} finance portalHeading className="rv-content">
    <FinanceDestinationReview key={id} id={id} />
  </MoneyFrame>
}

function FinanceDestinationReview({ id }: { id: string }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const read = useMoneyRead<StaffDestinationReviewDetail>(`staff/refund-destination-reviews/${id}/`, locale)
  if (read.isError || !read.data) return <ReadState error={read.error} retry={() => void read.refetch()} />
  const review = read.data
  return <div className="money-stack">
    <section className="money-card money-form-card">
      <div className="money-detail-header">
        <h2><Money value={review.amount_minor} unit={review} /></h2><State value={review.state} />
      </div>
      <dl className="money-facts">
        <div><dt>{t.customer}</dt><dd><bdi>{review.customer_email}</bdi></dd></div>
      </dl>
      {review.state === 'ready' && <StatusMessage tone="success">{t.destinationReadyForCustomer}</StatusMessage>}
      {review.state === 'needs_review' && review.authorized && <p>{t.financeAuthorizedRefund}</p>}
      {review.state === 'destination_changed' && <StatusMessage tone="pending">{t.refundAuthorizationDestinationChanged}</StatusMessage>}
      {review.state === 'needs_review' && !review.sources.length &&
        <button type="button" className="button button-secondary" disabled={read.isFetching} onClick={() => void read.refetch()}>{t.refreshReview}</button>}
      {review.state === 'balance_changed' && <StatusMessage tone="pending">{t.destinationReviewBalance}</StatusMessage>}
      {review.refund_id && <Link className="button button-secondary" to={`${base}/refunds/${review.refund_id}`}>{t.viewRefund}</Link>}
      <Link className="button button-secondary" to={`${base}/refunds`}>{t.refunds}</Link>
    </section>
    {review.sources.map((source) => <SourceReview key={source.source_id} source={source} />)}
  </div>
}

export function FinanceTopupPage() {
  const t = useMoneyCopy()
  const { id = '' } = useParams()
  return <MoneyFrame title={t.topupDetails} finance portalHeading className="rv-content">
    <FinanceTopup key={id} id={id} />
  </MoneyFrame>
}

function FinanceTopup({ id }: { id: string }) {
  const { locale } = usePreferences()
  const t = useMoneyCopy()
  const read = useMoneyRead<StaffTopup>(`staff/topups/${id}/`, locale)
  if (read.isError || !read.data) return <ReadState error={read.error} retry={() => void read.refetch()} />
  const data = read.data
  return <div className="money-detail-grid">
    <div className="money-stack">
      <section className="money-card money-detail">
        <TopupSummary data={data} />
        <dl className="money-facts">
          <div><dt>{t.customer}</dt><dd><bdi>{data.customer_email}</bdi></dd></div>
          {data.correction_reason && <div><dt>{t.reason}</dt><dd><bdi>{data.correction_reason}</bdi></dd></div>}
        </dl>
      </section>
      <section className="money-card money-detail">
        <h2>{t.transferAccount}</h2>
        <ReceivingAccount channel={data.channel} currency={data.currency} />
      </section>
      <section className="money-card"><ProofViewer id={id} proof={data.proof} refresh={async () => (await read.refetch()).data?.proof ?? null} /></section>
    </div>
    <TopupReview data={data} />
  </div>
}

function asDecimal(raw: string | null | undefined, exponent: number) {
  if (!raw) return ''
  if (exponent === 0) return raw
  const digits = raw.padStart(exponent + 1, '0')
  return `${digits.slice(0, -exponent)}.${digits.slice(-exponent)}`
}

function TopupReview({ data }: { data: StaffTopup }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const operation = useFinancialAction()
  const focus = useConfirmationFocus()
  const review = data.review
  const channel = data.channel
  const active = ['submitted', 'needs_matching', 'matched'].includes(data.state)
  const recordedDifference = data.review_status === 'customer_confirmation_required'
  const [reasonMode, setReasonMode] = useState<'reject' | 'correct'>()
  const correctionPreview = useMoneyRead<TopupCorrectionPreview>(
    `staff/topups/${data.id}/correction-preview/`, locale, reasonMode === 'correct',
  )
  const correction = correctionPreview.isError ? undefined : correctionPreview.data
  const [reason, setReason] = useState('')
  const [reviewOpen, setReviewOpen] = useState(!review)
  const [confirmation, setConfirmation] = useState<{
    method: string; body: object; title: string; verified?: { reference: string; amount: string }; success?: string
    correction?: TopupCorrectionPreview
  }>()
  async function save({ method, body, success }: NonNullable<typeof confirmation>) {
    await operation.run(method, async () => {
      let result: StaffTopup
      try {
        result = await moneyPost<StaffTopup>(`staff/topups/${data.id}/${method}/`, locale, body)
      } catch (error) {
        if (error instanceof RequestError && error.code === 'topup_correction_changed') {
          setConfirmation(undefined)
          focus.restore()
        }
        throw error
      }
      setReasonMode(undefined)
      setReason('')
      setReviewOpen(false)
      setConfirmation(undefined)
      if (method === 'approve' || method === 'review-and-approve') {
        if (result.state === 'approved') return t.topupCredited
        if (result.state === 'needs_matching') return t.differenceRecorded
        if (result.state === 'corrected') return t.topupAlreadyCorrected
      }
      if (method === 'correct') {
        return result.reversed_minor === '0' ? t.correctionPendingReview : t.correctionRecorded
      }
    }, { recover: true, success })
  }
  return <section className="money-card money-form-card money-stack">
    <h2>{review ? t.review : t.reviewTransfer}</h2>
    {review && <dl className="money-facts">
      {review.reference && <div><dt>{t.receivedReference}</dt><dd><bdi>{review.reference}</bdi></dd></div>}
      {review.amount_minor && <div><dt>{t.amount}</dt><dd><Money unit={{ currency: review.currency, exponent: data.exponent }} value={review.amount_minor} /></dd></div>}
      {review.transferred_on && <div><dt>{t.transferDay}</dt><dd><bdi>{review.transferred_on}</bdi></dd></div>}
      {review.note && <div><dt>{t.note}</dt><dd><bdi>{review.note}</bdi></dd></div>}
    </dl>}
    <FormStatus {...operation.feedback} />
    {active && !reviewOpen && <button type="button" className="button button-secondary" disabled={operation.pending || !!operation.unconfirmed}
      onClick={() => setReviewOpen(true)}>{t.newReview}</button>}
    {active && reviewOpen && <form key={review?.id ?? 'initial'} className="account-form" onSubmit={(event) => {
      event.preventDefault()
      const form = new FormData(event.currentTarget)
      const { amount, reference, transferred_on, note } = fields(form, 'reference', 'amount', 'transferred_on', 'note')
      const previous_review_id = review?.id ?? null
      if ((event.nativeEvent as SubmitEvent).submitter?.getAttribute('data-action') === 'wait') {
        if (!note.trim()) { operation.fail(t.waitReason); return }
        focus.remember()
        setConfirmation({
          method: 'match', title: t.waitForTransfer, success: t.transferWaiting,
          body: { institution: channel.institution, receiving_account: channel.receiving_account, currency: data.currency, previous_review_id, note },
        })
        return
      }
      const amount_minor = parseMoney(amount, data.exponent)
      if (!amount_minor) { operation.fail(t.amountInvalid); return }
      const customer_confirmed = form.has('customer_confirmed')
      if (customer_confirmed && (!note.trim() || reference !== review?.reference ||
        amount_minor !== review.amount_minor || transferred_on !== review.transferred_on)) {
        operation.fail(t.confirmedEvidenceRequired)
        return
      }
      const shouldCredit = customer_confirmed || (reference.toUpperCase() === data.submitted_reference.toUpperCase() && amount_minor === data.requested_minor)
      focus.remember()
      setConfirmation({
        method: 'review-and-approve', title: shouldCredit ? t.approve : t.recordDifference,
        verified: { reference, amount: amount_minor },
        body: { reference, amount_minor, transferred_on, previous_review_id, customer_confirmed, note },
      })
    }}>
      <p>{t.topupHelp}</p>
      <fieldset className="money-fieldset" disabled={operation.pending || !!confirmation || !!operation.unconfirmed}>
        <div className="account-fields-pair">
          <ReferenceField label={t.receivedReference} name="reference" defaultValue={review?.reference || data.submitted_reference} />
          <AmountField label={`${t.amount} (${data.currency})`} defaultValue={asDecimal(review?.amount_minor ?? data.requested_minor, data.exponent)} />
          <AccountField label={t.transferDay} name="transferred_on" type="date" defaultValue={review?.transferred_on ?? ''}
            hint={t.transferDayHint} required />
        </div>
        <AccountField label={t.note} name="note" maxLength={500} defaultValue={recordedDifference ? '' : review?.note} />
        {recordedDifference && <label className="money-check"><input type="checkbox" name="customer_confirmed" />{t.confirmed}</label>}
        <label className="money-check"><input type="checkbox" name="record_checked" required />{t.transferChecked}</label>
        <div className="money-actions">
          <SubmitButton pending={operation.pending}>{t.reviewDecision}</SubmitButton>
          <button type="submit" formNoValidate data-action="wait" className="button button-secondary">{t.waitForTransfer}</button>
        </div>
      </fieldset>
    </form>}
    <div className="money-actions">
      {data.state === 'matched' && review?.matched && !reviewOpen && <button type="button" className="button button-secondary" hidden={!!confirmation}
        disabled={operation.pending || !!operation.unconfirmed} onClick={() => {
          focus.remember()
          setConfirmation({
            method: 'approve', body: { review_id: review.id }, title: t.approve,
            verified: { reference: review.reference, amount: review.amount_minor ?? data.requested_minor },
          })
        }}>{t.approve}</button>}
      {(active || data.state === 'approved') && !confirmation && !reasonMode && <button className="button button-secondary" type="button"
        disabled={operation.pending || !!operation.unconfirmed} onClick={() => setReasonMode(active ? 'reject' : 'correct')}>{active ? t.reject : t.correct}</button>}
    </div>
    {reasonMode && <form className="account-form" hidden={!!confirmation} onSubmit={(event) => {
      event.preventDefault()
      if (reasonMode === 'correct' && (!correction || correctionPreview.isFetching)) return
      focus.remember()
      if (reasonMode === 'correct' && correction) {
        setConfirmation({
          method: 'correct',
          body: { reason, expected_deductible_minor: correction.deductible_minor },
          title: correction.deductible_minor === '0' ? t.confirmCorrectionReview : t.confirmCorrection,
          correction,
        })
      } else {
        setConfirmation({ method: 'reject', body: { reason }, title: t.confirmAction })
      }
    }}>
      {reasonMode === 'correct' && (correction
        ? <CorrectionAmounts preview={correction} data={data} />
        : <ReadState error={correctionPreview.error} retry={() => void correctionPreview.refetch()} />)}
      <AccountField label={reasonMode === 'correct' ? t.correctionReason : t.reason} name="reason" required maxLength={500}
        value={reason} onChange={(event) => setReason(event.target.value)} />
      <div className="money-actions">
        <SubmitButton disabled={reasonMode === 'correct' && (!correction || correctionPreview.isFetching)}>
          {reasonMode === 'reject' ? t.reject : correction?.deductible_minor === '0' ? t.reviewCorrectionRemainder : t.reviewCorrection}
        </SubmitButton>
        <button className="button button-secondary" type="button" onClick={() => { setReasonMode(undefined); setReason('') }}>{t.cancel}</button>
      </div>
    </form>}
    {confirmation && <Confirmation>
      <strong>{confirmation.title}</strong>
      {confirmation.verified && <p><bdi>{confirmation.verified.reference}</bdi> · <Money unit={data} value={confirmation.verified.amount} /></p>}
      {confirmation.correction && <>
        <dl className="money-facts">
          {data.verified_minor && <div><dt>{t.verified}</dt><dd><Money unit={data} value={data.verified_minor} /></dd></div>}
          <div><dt>{t.correctionReason}</dt><dd><bdi>{reason}</bdi></dd></div>
        </dl>
        <CorrectionAmounts preview={confirmation.correction} data={data} />
      </>}
      <div className="money-actions">
        <SubmitButton type="button" pending={operation.pending} onClick={() => void save(confirmation)}>
          {operation.unconfirmed ? t.retry : confirmation.correction?.deductible_minor === '0' ? t.recordCorrectionRemainder
            : confirmation.method === 'correct' ? t.correct : t.confirm}
        </SubmitButton>
        <button type="button" disabled={operation.pending || !!operation.unconfirmed} className="button button-secondary" onClick={() => { setConfirmation(undefined); focus.restore() }}>{t.cancel}</button>
      </div>
    </Confirmation>}
    {!active && !review && <p className="muted">{t.empty}</p>}
  </section>
}

function CorrectionAmounts({ preview, data }: { preview: TopupCorrectionPreview; data: StaffTopup }) {
  const t = useMoneyCopy()
  return <>
    <dl className="money-facts">
      <div><dt>{t.correctionDeductible}</dt><dd><Money unit={data} value={preview.deductible_minor} /></dd></div>
      {preview.held_minor !== '0' && <div><dt>{t.correctionHeld}</dt><dd><Money unit={data} value={preview.held_minor} /></dd></div>}
      {preview.remainder_minor !== '0' && <div><dt>{t.remainder}</dt><dd><Money unit={data} value={preview.remainder_minor} /></dd></div>}
    </dl>
    <StatusMessage tone="pending">
      {preview.deductible_minor === '0' ? t.correctionZero : `${t.correctionHelp} ${t.correctionScope}`}
    </StatusMessage>
  </>
}

export function FinanceRefundPage() {
  const t = useMoneyCopy()
  const { id = '' } = useParams()
  return <MoneyFrame title={t.refundDetails} finance portalHeading className="rv-content">
    <FinanceRefund key={id} id={id} />
  </MoneyFrame>
}

function FinanceRefund({ id }: { id: string }) {
  const { locale } = usePreferences()
  const t = useMoneyCopy()
  const read = useMoneyRead<StaffRefundDetail>(`staff/refunds/${id}/`, locale)
  if (read.isError || !read.data) return <ReadState error={read.error} retry={() => void read.refetch()} />
  const data = read.data
  return <div className="money-detail-grid">
    <section className="money-card money-detail">
      <RefundSummary data={data} />
      <dl className="money-facts"><div><dt>{t.customer}</dt><dd><bdi>{data.customer_email}</bdi></dd></div></dl>
      {import.meta.env.VITE_RENTIVA_FINANCE_PREVIEW && <StatusMessage tone="pending">{t.refundPreviewOnly}</StatusMessage>}
    </section>
    <section className="money-stack" aria-label={t.parts}>
      {data.parts.map((part) => <PartReview key={part.id} part={part} refund={data} />)}
    </section>
  </div>
}

function PartReview({ part, refund }: { part: StaffRefundPart; refund: Refund }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const operation = useFinancialAction()
  const focus = useConfirmationFocus()
  const [proposal, setProposal] = useState<{ action: RefundAction; body: object; label: string; evidence?: string }>()
  const [form, setForm] = useState<'reject' | 'match'>()
  const modifiable = part.state === 'requested' || part.state === 'needs_consent'
  const reconcilable = part.state === 'sent' || part.state === 'unknown' || part.state === 'processing'
  const attempt = part.attempt
  const disabled = operation.pending || !!operation.unconfirmed
  function propose(action: RefundAction, label: string, body: object = {}, evidence?: string) {
    focus.remember()
    setProposal({ action, label, body, evidence })
  }
  return <article className="money-card money-form-card money-stack">
    <div className="money-detail-header"><div><p>{t.source} #{part.source_id}</p><h2><Money value={part.amount_minor} unit={refund} /></h2></div><State value={part.state} /></div>
    <dl className="money-facts">
      <div><dt>{t.refundPayeeAccount}</dt><dd><bdi dir="ltr">{part.destination.account}</bdi> · {t.version} {part.destination_version}</dd></div>
      <div><dt>{t.payer}</dt><dd><bdi dir="ltr">{part.payer_reference}</bdi></dd></div>
      <div><dt>{t.originalTransferReference}</dt><dd><Link to={`${base}/topups/${part.topup_id}`}><bdi dir="ltr">{part.transfer_reference}</bdi></Link></dd></div>
      {attempt && <div><dt>{t.attempt}</dt><dd><bdi>{attempt.send_reference}</bdi></dd></div>}
      {part.reason && <div><dt>{t.reason}</dt><dd><bdi>{part.reason}</bdi></dd></div>}
    </dl>
    {part.state === 'needs_consent' && <StatusMessage tone="pending">{t.states.needs_consent}</StatusMessage>}
    {part.state === 'unknown' && <StatusMessage tone="pending">{t.unknownHelp}</StatusMessage>}
    {part.state === 'processing' && <p>{t.processingHelp}</p>}
    {part.state === 'sent' && <p>{t.frozen}</p>}
    <div className="money-actions" hidden={!!proposal}>
      {part.state === 'requested' && <button className="button button-secondary" type="button" disabled={disabled} onClick={() => propose('start', t.start, {})}>{t.start}</button>}
      {modifiable && <button className="button button-secondary" type="button" disabled={disabled} onClick={() => setForm('reject')}>{t.reject}</button>}
      {part.state === 'processing' && <>
        <button className="button button-secondary" type="button" disabled={disabled} onClick={() => propose('report', t.sent, { outcome: 'sent' })}>{t.sent}</button>
        <button className="button button-secondary" type="button" disabled={disabled} onClick={() => propose('report', t.unknown, { outcome: 'unknown' })}>{t.unknown}</button>
      </>}
      {attempt && reconcilable && form !== 'match' &&
        <button className="button button-secondary" type="button" disabled={disabled} onClick={() => setForm('match')}>{t.match}</button>}
    </div>
    {form === 'reject' && modifiable && <form className="account-form" hidden={!!proposal} onSubmit={(event) => {
      event.preventDefault()
      propose('reject', t.reject, fields(new FormData(event.currentTarget), 'reason'))
    }}>
      <AccountField label={t.refundCustomerReason} name="reason" hint={t.refundCustomerReasonHint} maxLength={500} required />
      <SubmitButton>{t.reject}</SubmitButton>
    </form>}
    {form === 'match' && attempt && reconcilable && <form className="account-form" hidden={!!proposal} onSubmit={(event) => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      const values = fields(data, 'outcome', 'verification_reference', 'reason', 'currency')
      const amount_minor = parseMoney(String(data.get('amount') ?? ''), refund.exponent)
      if (!amount_minor) { operation.fail(t.amountInvalid); return }
      if (amount_minor !== part.amount_minor || values.currency !== refund.currency) {
        operation.fail(t.matchAmountMismatch)
        return
      }
      propose('match', values.outcome === 'complete' ? t.complete : t.unsent, {
        ...values, amount_minor, send_reference: attempt.send_reference, destination_id: attempt.destination_id,
      }, values.verification_reference)
    }}>
      <label className="money-select">{t.proofOutcome}<select name="outcome" defaultValue="" required>
        <option value="" disabled>—</option><option value="complete">{t.complete}</option><option value="unsent">{t.unsent}</option>
      </select></label>
      <p>{t.matchPrefillHint}</p>
      <div className="account-fields-pair">
        <AmountField label={t.recordAmount} defaultValue={asDecimal(part.amount_minor, refund.exponent)} />
        <AccountField label={t.currency} name="currency" defaultValue={refund.currency} maxLength={3} pattern="[A-Z]{3}" dir="ltr" required />
      </div>
      <ReferenceField label={t.matchEvidence} name="verification_reference" hint={t.matchEvidenceHint} />
      <AccountField label={t.refundCustomerReason} name="reason" hint={t.refundCustomerReasonHint} maxLength={500} required />
      <label className="money-check"><input type="checkbox" required />{t.matchReview}</label>
      <div className="money-actions">
        <SubmitButton>{t.match}</SubmitButton>
        <button className="button button-secondary" type="button" onClick={() => setForm(undefined)}>{t.cancel}</button>
      </div>
    </form>}
    {proposal && <Confirmation>
      <strong>{proposal.label}</strong>
      {proposal.action === 'start' && <p>{t.startHelp}</p>}
      {proposal.action === 'match' && <dl className="money-facts">
        <div><dt>{t.refundPayeeAccount}</dt><dd><bdi dir="ltr">{part.destination.account}</bdi></dd></div>
        <div><dt>{t.amount}</dt><dd><Money value={part.amount_minor} unit={refund} /></dd></div>
        <div><dt>{t.matchEvidence}</dt><dd><bdi dir="ltr">{proposal.evidence}</bdi></dd></div>
      </dl>}
      <div className="money-actions">
        <SubmitButton type="button" pending={operation.pending} onClick={() => void operation.run(proposal.action, async (key) => {
          await refundWrite(`staff/refund-parts/${part.id}/${proposal.action}/`, locale, proposal.action, proposal.body, key)
          setProposal(undefined)
          setForm(undefined)
        }, { recover: true })}>{operation.unconfirmed ? t.retry : t.confirm}</SubmitButton>
        <button type="button" className="button button-secondary" disabled={disabled} onClick={() => { setProposal(undefined); focus.restore() }}>{t.cancel}</button>
      </div>
    </Confirmation>}
    <FormStatus {...operation.feedback} />
  </article>
}

function SourceQueue() {
  const { locale } = usePreferences()
  const t = useMoneyCopy()
  const [page, change] = useState(1)
  const list = useMoneyPage<Source>('staff/refund-sources/', locale, page)
  if (list.isError || !list.data) return <ReadState error={list.error} retry={() => void list.refetch()} />
  return <section className="money-stack" aria-label={t.sources}>
    {!list.data.results.length && <div className="money-card money-empty">{t.empty}</div>}
    {list.data.results.map((source) => <SourceReview key={source.source_id} source={source} />)}
    <Pagination page={page} change={change} data={list.data} />
  </section>
}

function SourceReview({ source }: { source: Source }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const operation = useFinancialAction()
  const focus = useConfirmationFocus()
  const [editing, setEditing] = useState<{ destination: Source['destination']; reference: string }>()
  const [draft, setDraft] = useState<{
    payer_reference: string; account: string; verification_reference: string; reason: string
    transfer_reference: string; expected_version: number; available: boolean
  }>()
  const [leftPending, setLeftPending] = useState(false)
  const destination = source.destination
  const original = useMoneyRead<StaffTopup>(`staff/topups/${source.topup_id}/`, locale, !!editing).data
  const alreadyVerified = destination?.available
  return <article className="money-card money-form-card money-stack">
    <div className="money-detail-header">
      <div><p>{t.source} #{source.source_id} · {t.originalTransferReference}</p><h2><bdi>{source.transfer_reference}</bdi></h2></div>
      <State value={source.state} />
    </div>
    {destination && <dl className="money-facts">
      <div><dt>{t.destination}</dt><dd><bdi>{destination.account}</bdi> · {t.version} {destination.version}</dd></div>
      <div><dt>{t.verification}</dt><dd><bdi>{destination.verification_reference}</bdi></dd></div>
      <div><dt>{t.reason}</dt><dd><bdi>{destination.reason}</bdi></dd></div>
    </dl>}
    <div className="money-actions">
      <Link className="button button-secondary" to={`${base}/topups/${source.topup_id}`}>{t.originalTopup}</Link>
      {!editing && <button type="button" className="button button-secondary" onClick={() => {
        setLeftPending(false)
        setEditing({ destination, reference: source.transfer_reference })
      }}>{t.verify}</button>}
    </div>
    {leftPending && !alreadyVerified && <StatusMessage tone="pending">{t.destinationLeftPending}</StatusMessage>}
    {editing && <form className="account-form" onSubmit={(event) => {
      event.preventDefault()
      const form = new FormData(event.currentTarget)
      const { payer_reference, account, verification_reference, reason } = fields(form, 'payer_reference', 'account', 'verification_reference', 'reason')
      focus.remember()
      setDraft({ payer_reference, account, verification_reference, reason,
        transfer_reference: editing.reference, expected_version: editing.destination?.version ?? 0, available: form.has('available') })
    }}>
      <p>{t.destinationHelp}</p>
      {original && <dl className="money-facts">
        <div><dt>{t.institution}</dt><dd><bdi>{original.channel.institution_name}</bdi></dd></div>
        {original.verified_minor && <div><dt>{t.originalTransferAmount}</dt><dd><Money unit={original} value={original.verified_minor} /></dd></div>}
        {original.review?.transferred_on && <div><dt>{t.transferDay}</dt><dd><bdi>{original.review.transferred_on}</bdi></dd></div>}
      </dl>}
      <StatusMessage tone="pending">{t.senderDetailsMissing}</StatusMessage>
      <fieldset className="money-fieldset" disabled={!!draft}>
        <div className="account-fields-pair">
          <ReferenceField label={t.payer} name="payer_reference" hint={t.payerHint} />
          <ReferenceField label={t.destinationAccount} name="account" defaultValue={editing.destination?.account} hint={t.destinationAccountHint} />
          <ReferenceField label={t.verification} name="verification_reference"
            defaultValue={editing.destination?.verification_reference ?? editing.reference} hint={t.destinationEvidenceHint} />
          <AccountField label={t.reason} name="reason" maxLength={500} hint={t.destinationReasonHint} required />
        </div>
        <label className="money-check"><input type="checkbox" name="sender_checked" required />{t.senderChecked}</label>
        <label className="money-check"><input type="checkbox" name="available" defaultChecked={editing.destination?.available ?? true} />{t.destinationAvailable}</label>
        <div className="money-actions">
          <SubmitButton>{t.verify}</SubmitButton>
          <button type="button" className="button button-secondary" onClick={() => {
            setEditing(undefined)
            setLeftPending(!alreadyVerified)
          }}>{alreadyVerified ? t.cancel : t.leaveDestinationPending}</button>
        </div>
      </fieldset>
    </form>}
    {draft && <Confirmation><strong>{t.verify}</strong>
      <dl className="money-facts">
        <div><dt>{t.destinationAccount}</dt><dd><bdi>{draft.account}</bdi></dd></div>
        <div><dt>{t.verification}</dt><dd><bdi>{draft.verification_reference}</bdi></dd></div>
      </dl>
      <div className="money-actions">
      <SubmitButton type="button" pending={operation.pending} onClick={() => void operation.run('verify', async () => {
        await moneyPost(`staff/refund-sources/${source.source_id}/destination/`, locale, draft)
        setDraft(undefined)
        setEditing(undefined)
      }, { recover: true })}>{operation.unconfirmed ? t.retry : t.confirm}</SubmitButton>
      <button type="button" className="button button-secondary" disabled={operation.pending || !!operation.unconfirmed} onClick={() => { setDraft(undefined); focus.restore() }}>{t.cancel}</button>
    </div></Confirmation>}
    <FormStatus {...operation.feedback} />
  </article>
}
