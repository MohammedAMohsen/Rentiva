import { useEffect, useId, useState } from 'react'
import { ArrowDownLeft, ArrowUpRight, ChartNoAxesColumn, Check, Clock3, List, Lock, LockKeyhole, LockKeyholeOpen, Plus, ReceiptText, Wallet } from 'lucide-react'
import { Link, NavLink, useLocation, useNavigate, useParams } from 'react-router-dom'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import { useIdentityDetails } from '../account/api'
import { RequestError } from '../requests'
import { sessionRequest } from '../account/session'
import { isUncertain, moneyPost, parseMoney, readRefundRecovery, refundWrite, saveRefundRecovery, useMoneyPage, useMoneyRead } from './api'
import type { Balance, DestinationReview, Entry, Evidence, PendingRefund, Preview, Refund, RefundDetail, Topup, TopupChannel, TopupDetail, TopupInstructions } from './api'
import {
  AmountField, DateTime, FormStatus, Money, MoneyFrame, Pagination, ProofViewer, ReadState,
  ReceivingAccount, ReferenceField, State, SubmitButton, Timeline, TransactionLink, useFinancialAction, useMoneyCopy,
} from './ui'

type Tab = 'ledger' | 'topups' | 'refunds'
type OperatingStatus = ReturnType<typeof useMoneyRead<{ topups_enabled: boolean }>>
const walletPath = '/account/wallet'

export default function WalletPage({ tab = 'ledger' }: { tab?: Tab }) {
  const t = useMoneyCopy()
  return <MoneyFrame title={t.wallet} className="wallet-page">
    <WalletContent tab={tab} />
  </MoneyFrame>
}

function WalletContent({ tab }: { tab: Tab }) {
  const { locale } = usePreferences()
  const balance = useMoneyRead<Balance>('wallet/', locale)
  const operating = useMoneyRead<{ topups_enabled: boolean }>('operating-status/', locale)
  if (balance.isError || !balance.data) return <ReadState error={balance.error} retry={() => void balance.refetch()} />
  return <WalletActivity key={tab} tab={tab} balance={balance.data} operating={operating} />
}

function WalletActivity({ tab, balance, operating }: { tab: Tab; balance: Balance; operating: OperatingStatus }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const [page, change] = useState(1)
  const firstLedgerPage = useMoneyPage<Entry>('wallet/ledger/', locale, 1, tab === 'ledger' && page === 1)
  const otherLedgerPage = useMoneyPage<Entry>('wallet/ledger/', locale, page, tab === 'ledger' && page !== 1)
  return <>
    <WalletSummary data={balance} operating={operating}
      latest={tab === 'ledger' && !firstLedgerPage.isError ? firstLedgerPage.data?.results[0] : undefined} />
    <div className="money-card wallet-activity">
      <nav className="wallet-tabs" aria-label={t.wallet}>
        <NavLink to={walletPath} end><List size={17} aria-hidden="true" />{t.ledger}</NavLink>
        <NavLink to={`${walletPath}/topups`}><ReceiptText size={17} aria-hidden="true" />{t.topups}</NavLink>
        <NavLink to={`${walletPath}/refunds`}><ArrowUpRight size={17} aria-hidden="true" />{t.refunds}</NavLink>
      </nav>
      {tab === 'ledger' ? <Ledger unit={balance} page={page} change={change} list={page === 1 ? firstLedgerPage : otherLedgerPage} /> : <div className="wallet-requests">
        {tab === 'refunds' && <CustomerDestinationReviews />}
        <CustomerRequests key={tab} tab={tab} />
      </div>}
    </div>
  </>
}

const balanceDigits = new Intl.NumberFormat('en-US')

function BalanceAmount({ value, unit, large = false, signed = false }: {
  value: string; unit: Balance; large?: boolean; signed?: boolean
}) {
  const { currency, exponent } = unit
  const className = large ? 'wb-amount wb-amount-large' : 'wb-amount'
  if (!currency || exponent === null) return <bdi dir="ltr" className={className}>—</bdi>
  const minor = BigInt(value)
  const magnitude = minor < 0n ? -minor : minor
  const divisor = 10n ** BigInt(exponent)
  const integer = balanceDigits.format(magnitude / divisor)
  const fraction = exponent > 0 ? `.${String(magnitude % divisor).padStart(exponent, '0')}` : ''
  const sign = minor < 0n ? '−' : signed && minor > 0n ? '+' : ''
  return <bdi dir="ltr" className={className}>
    <span className="wb-number"><span>{sign}{integer}</span>{fraction && <span className="wb-decimals">{fraction}</span>}</span>
    {' '}<span className="wb-currency">{currency}</span>
  </bdi>
}

function WalletSummary({ data, operating, latest }: {
  data: Balance; operating: OperatingStatus; latest?: Entry
}) {
  const t = useMoneyCopy()
  const labelId = useId()
  const total = String(BigInt(data.available_minor) + BigInt(data.held_minor))
  const movement = latest ? ledgerMovement(latest) : undefined
  const formatReady = !!data.currency && data.exponent !== null
  return <section className="wallet-overview" aria-labelledby={labelId}>
    <div className="wb-top">
      <div className="wb-balance">
        <h2 id={labelId} className="wb-label"><span className="wb-chip wb-chip-brand"><Wallet size={15} aria-hidden="true" /></span>{t.available}</h2>
        <BalanceAmount value={data.available_minor} unit={data} large />
        {formatReady
          ? <p className="wb-status"><Check size={12} strokeWidth={2.6} aria-hidden="true" />{t.availableHint}</p>
          : <p className="wb-notice">{t.noCurrency}</p>}
      </div>
      <div className="wb-action-area">
        <div className="wb-actions">
          {operating.data?.topups_enabled && <Link to={`${walletPath}/topups/new`} className="button wb-button wb-button-primary"><Plus size={16} aria-hidden="true" />{t.add}</Link>}
          {data.available_minor !== '0' && <Link to={`${walletPath}/refunds/new`} className="button wb-button wb-button-secondary">{t.withdraw}</Link>}
        </div>
        {operating.isError ? <p className="wb-notice" role="status">{t.failed} <button type="button" className="money-text-button" onClick={() => void operating.refetch()}>{t.retry}</button></p>
          : operating.data && !operating.data.topups_enabled && <p className="wb-notice">{t.topupClosed}</p>}
      </div>
    </div>
    <div className="wb-stats">
      <div className="wb-tile">
        <span className="wb-chip wb-chip-held"><Lock size={15} aria-hidden="true" /></span>
        <div className="wb-tile-text">
          <p className="wb-tile-label">{t.held}</p>
          <BalanceAmount value={data.held_minor} unit={data} />
        </div>
      </div>
      <div className="wb-tile">
        <span className="wb-chip wb-chip-total"><ChartNoAxesColumn size={15} aria-hidden="true" /></span>
        <div className="wb-tile-text">
          <p className="wb-tile-label">{t.totalBalance}</p>
          <BalanceAmount value={total} unit={data} />
        </div>
      </div>
      {latest && movement && <div className={`wb-tile wb-tile-movement ${movement.tone}`}>
        <span className="wb-chip"><movement.Icon size={15} aria-hidden="true" /></span>
        <div className="wb-tile-text">
          <p className="wb-tile-label">
            <span>{t.lastMovement}</span>{' '}<span className="wb-tile-date"><DateTime value={latest.created_at} /></span>
          </p>
          <BalanceAmount value={latest.delta_available} unit={data} signed />
        </div>
      </div>}
    </div>
  </section>
}

function Ledger({ unit, page, change, list }: {
  unit: Balance; page: number; change: (page: number) => void; list: ReturnType<typeof useMoneyPage<Entry>>
}) {
  const t = useMoneyCopy()
  if (list.isError || !list.data) return <ReadState error={list.error} retry={() => void list.refetch()} />
  return <section aria-label={t.ledger}>
    {!list.data.results.length ? <p className="money-empty">{t.walletLedgerEmpty}</p> :
      <div className="money-ledger" role="table" aria-label={t.ledger}>
        <div role="row" className="money-ledger-head">
          <span role="columnheader">{t.activity}</span>
          <span role="columnheader">{t.availableChange}</span>
          <span role="columnheader">{t.heldChange}</span>
        </div>
        {list.data.results.map((entry) => <LedgerRow key={entry.id} entry={entry} unit={unit} />)}
      </div>}
    <Pagination page={page} change={change} data={list.data} />
  </section>
}

function ledgerMovement(entry: Entry) {
  const tone = entry.delta_available.startsWith('-') ? 'money-debit' : entry.delta_available === '0' ? 'muted' : 'money-credit'
  const Icon = entry.kind === 'hold' ? LockKeyhole : entry.kind === 'release' ? LockKeyholeOpen
    : tone === 'money-debit' ? ArrowUpRight : tone === 'money-credit' ? ArrowDownLeft : ReceiptText
  return { tone, Icon }
}

function LedgerRow({ entry, unit }: { entry: Entry; unit: Balance }) {
  const t = useMoneyCopy()
  const { tone, Icon } = ledgerMovement(entry)
  return <div role="row" className="money-ledger-row">
    <span role="cell" className="wallet-ledger-activity">
      <span className="wallet-ledger-icon"><Icon size={17} aria-hidden="true" /></span>
      <span className="money-row-name">
        <strong>{t.kinds[entry.kind as keyof typeof t.kinds] ?? t.activity}</strong>
        <DateTime value={entry.created_at} />
      </span>
    </span>
    <span role="cell" className={`wallet-ledger-amount ${tone}`}>
      <span className="money-mobile-label" aria-hidden="true">{t.availableChange}</span><Money value={entry.delta_available} unit={unit} signed />
    </span>
    <span role="cell" className={`wallet-ledger-amount${entry.delta_held === '0' ? ' muted' : ''}`}>
      <span className="money-mobile-label" aria-hidden="true">{t.heldChange}</span><Money value={entry.delta_held} unit={unit} signed />
    </span>
  </div>
}

function CustomerRequests({ tab }: { tab: 'topups' | 'refunds' }) {
  const { locale } = usePreferences()
  const t = useMoneyCopy()
  const [page, change] = useState(1)
  const list = useMoneyPage<Topup | Refund>(`${tab}/`, locale, page)
  if (list.isError || !list.data) return <ReadState error={list.error} retry={() => void list.refetch()} />
  return <section aria-label={t[tab]}>
    {!list.data.results.length && <p className="money-empty">{tab === 'topups' ? t.walletTopupsEmpty : t.walletRefundsEmpty}</p>}
    {list.data.results.map((item) => <TransactionLink key={item.id} to={`${walletPath}/${tab}/${item.id}`}
      label={'submitted_reference' in item ? <bdi>{item.submitted_reference}</bdi> : t.withdraw}
      value={'requested_minor' in item ? item.verified_minor ?? item.requested_minor : item.amount_minor}
      unit={item} state={item.state} date={item.created_at} />)}
    <Pagination page={page} change={change} data={list.data} />
  </section>
}

function CustomerDestinationReviews() {
  const { locale } = usePreferences()
  const t = useMoneyCopy()
  const [page, change] = useState(1)
  const list = useMoneyPage<DestinationReview>('refund-destination-reviews/', locale, page)
  if (list.error instanceof RequestError && list.error.code === 'refund_channel_unavailable') return null
  if (list.isError || !list.data) return <ReadState error={list.error} retry={() => void list.refetch()} />
  if (!list.data.results.length && page === 1) return null
  return <section className="wallet-verification-list" aria-label={t.destinationReviews}>
    <h2>{t.destinationReviews}</h2>
    {list.data.results.map((review) => <TransactionLink key={review.id}
      to={`${walletPath}/refunds/reviews/${review.id}`} label={t.destinationReview}
      value={review.amount_minor} unit={review} state={review.state} date={review.created_at} />)}
    <Pagination page={page} change={change} data={list.data} />
  </section>
}

export function CustomerDestinationReviewPage() {
  const { id = '' } = useParams()
  const t = useMoneyCopy()
  return <MoneyFrame title={t.destinationReview} back>
    <CustomerDestinationReview key={id} id={id} />
  </MoneyFrame>
}

function CustomerDestinationReview({ id }: { id: string }) {
  const { locale } = usePreferences()
  const t = useMoneyCopy()
  const { state } = useLocation()
  const read = useMoneyRead<DestinationReview>(`refund-destination-reviews/${id}/`, locale)
  if (read.isError || !read.data) return <ReadState error={read.error} retry={() => void read.refetch()} />
  const review = read.data
  return <div className="money-stack">
    <section className="money-card money-form-card">
      <div className="money-detail-header">
        <h2><Money value={review.amount_minor} unit={review} /></h2><State value={review.state} />
      </div>
      {review.state === 'needs_review' && state?.verificationSent && <StatusMessage tone="success">
        {review.authorized ? t.refundAuthorizationSent : t.destinationReviewSent}
      </StatusMessage>}
      {review.state === 'needs_review' && <>
        <p>{review.authorized ? t.refundAuthorizationPending : t.destinationReviewPending}</p>
        <button type="button" className="button button-secondary" disabled={read.isFetching} onClick={() => void read.refetch()}>{t.refreshReview}</button>
      </>}
      {review.state === 'ready' && <p>{t.destinationReviewReady}</p>}
      {review.state === 'destination_changed' && <StatusMessage tone="pending">{t.refundAuthorizationDestinationChanged}</StatusMessage>}
      {review.state === 'balance_changed' && <>
        <p>{review.authorized ? t.refundAuthorizationBalanceChanged : t.destinationReviewBalance}</p>
        <Link className="button button-secondary" to={`${walletPath}/refunds/new`}>{t.chooseAnotherAmount}</Link>
      </>}
      {review.refund_id && <>
        <p>{t.destinationReviewSubmitted}</p>
        <Link className="button button-secondary" to={`${walletPath}/refunds/${review.refund_id}`}>{t.viewRefund}</Link>
      </>}
    </section>
    {(review.state === 'ready' || review.state === 'destination_changed') && <RefundReview presetAmount={review.amount_minor} />}
  </div>
}

export function NewTopupPage() {
  const t = useMoneyCopy()
  return <MoneyFrame title={t.add} intro={t.topupIntro} back><NewTopup /></MoneyFrame>
}

function NewTopup() {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  // Keep the displayed destination for the transfer started on this page.
  const instructions = useMoneyRead<TopupInstructions>('topups/instructions/', locale, true, 'static')
  const identity = useIdentityDetails(locale)
  if (!instructions.data || !identity.data) return <ReadState error={instructions.error ?? identity.error}
    retry={() => { void instructions.refetch(); void identity.refetch() }} />
  if (!instructions.data.channel) return <StatusMessage tone="pending">{t.topupClosed}</StatusMessage>
  return <TopupDestination key={identity.data.id} current={instructions.data.channel} owner={identity.data.id} />
}

function TopupDestination({ current, owner }: { current: TopupChannel; owner: number }) {
  const storageKey = `rentiva.topup-channel:${owner}`
  const [channel, setChannel] = useState(() => {
    try {
      const saved = JSON.parse(sessionStorage.getItem(storageKey) ?? 'null') as TopupChannel | null
      if (saved && (typeof saved.id === 'string' || saved.id === null) &&
        [saved.institution, saved.institution_name, saved.beneficiary, saved.receiving_account].every(value => typeof value === 'string')) {
        return saved
      }
    } catch {
      // Keep the instructions in memory when browser storage is unavailable.
    }
    return current
  })
  useEffect(() => {
    try { sessionStorage.setItem(storageKey, JSON.stringify(channel)) } catch { /* In-memory fallback. */ }
  }, [channel, storageKey])
  function clearChannel() {
    try { sessionStorage.removeItem(storageKey) } catch { /* In-memory fallback. */ }
  }
  return <NewTopupForm key={channel.id ?? 'legacy'} channel={channel} clearChannel={clearChannel}
    useCurrent={current.id !== channel.id ? () => setChannel(current) : undefined} />
}

function NewTopupForm({ channel, clearChannel, useCurrent }: {
  channel: TopupChannel; clearChannel: () => void; useCurrent?: () => void
}) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const navigate = useNavigate()
  const wallet = useMoneyRead<Balance>('wallet/', locale)
  const operating = useMoneyRead<{ topups_enabled: boolean }>('operating-status/', locale)
  const upload = useFinancialAction()
  const submit = useFinancialAction()
  const [fileName, setFileName] = useState('')
  const [uploaded, setUploaded] = useState<Evidence>()
  const [checked, setChecked] = useState<Evidence>()
  const evidence = checked ?? uploaded
  const expiry = evidence ? Date.parse(evidence.expires_at) : 0
  const [expiredFile, setExpiredFile] = useState<string>()
  useEffect(() => {
    if (!evidence) return
    const timeout = window.setTimeout(() => setExpiredFile(evidence.id), Math.max(0, expiry - Date.now()))
    return () => window.clearTimeout(timeout)
  }, [evidence, expiry])
  const [waitingFor, setWaitingFor] = useState<string>()
  useEffect(() => {
    if (!evidence || evidence.state !== 'pending' || evidence.id === expiredFile) return
    const id = evidence.id
    const controller = new AbortController()
    let timeout: number
    let checks = 0
    async function check() {
      try {
        const item = await sessionRequest<Evidence>(`files/${id}/`, locale, { signal: controller.signal })
        if (controller.signal.aborted) return
        if (item.state !== 'pending') { setChecked(item); return }
        checks += 1
        if (checks < 20) timeout = window.setTimeout(() => void check(), 1500)
        else setWaitingFor(id)
      } catch (error) {
        if (controller.signal.aborted) return
        if (error instanceof RequestError && (error.status === 422 || error.status === 404)) {
          setChecked({ id, state: 'rejected', expires_at: evidence!.expires_at })
        } else setWaitingFor(id)
      }
    }
    timeout = window.setTimeout(() => void check(), 800)
    return () => { controller.abort(); window.clearTimeout(timeout) }
  }, [evidence, locale, expiredFile])
  if (wallet.isError || operating.isError || !wallet.data || !operating.data) return <ReadState error={wallet.error ?? operating.error} retry={() => {
    void wallet.refetch(); void operating.refetch()
  }} />
  if (!operating.data.topups_enabled && !submit.unconfirmed) return <StatusMessage tone="pending">{t.topupClosed}</StatusMessage>
  const { exponent, currency } = wallet.data
  if (exponent === null || !currency) return <StatusMessage tone="error">{t.noCurrency}</StatusMessage>
  const ready = evidence?.state === 'ready' && expiredFile !== evidence.id
  return <section className="money-card money-form-card">
    {import.meta.env.VITE_RENTIVA_FINANCE_PREVIEW && <StatusMessage tone="pending">{t.previewOnly}</StatusMessage>}
    <div className="money-stack">
      <div><h2>{t.transferAccount}</h2><p>{useCurrent ? t.previousTransferInstructions : t.transferInstructions}</p></div>
      <ReceivingAccount channel={channel} currency={currency} />
      {useCurrent && <button type="button" className="button button-secondary" disabled={submit.pending || !!submit.unconfirmed}
        onClick={useCurrent}>{t.useCurrentTransferAccount}</button>}
    </div>
    <form className="account-form" onSubmit={(event) => {
      event.preventDefault()
      if (!evidence || (!ready && !submit.unconfirmed)) return
      const form = new FormData(event.currentTarget)
      const requested_minor = parseMoney(String(form.get('amount') ?? ''), exponent)
      if (!requested_minor) { submit.fail(t.amountInvalid); return }
      const values = { requested_minor, submitted_reference: String(form.get('reference') ?? ''), evidence_id: evidence.id, channel_id: channel.id }
      void submit.run('submit', async () => {
        const item = await moneyPost<Topup>('topups/', locale, values)
        clearChannel()
        navigate(`${walletPath}/topups/${item.id}`, { replace: true, state: { submitted: true } })
      }, { recover: true })
    }}>
      <div className="account-fields-pair">
        <AmountField label={`${t.amount} (${currency})`} readOnly={submit.pending || !!submit.unconfirmed} />
        <ReferenceField label={t.reference} name="reference" readOnly={submit.pending || !!submit.unconfirmed} />
      </div>
      <fieldset className="money-file" disabled={submit.pending || !!submit.unconfirmed}>
        <legend>{t.receipt}</legend>
        <label htmlFor="money-receipt">{t.receiptHint}</label>
        <input id="money-receipt" type="file" accept="image/png,image/jpeg,image/webp" disabled={upload.pending} onChange={(event) => {
          const file = event.currentTarget.files?.[0]
          event.currentTarget.value = ''
          if (!file || upload.pending) return
          setUploaded(undefined)
          setChecked(undefined)
          setFileName(file.name)
          if (file.size > 5 * 1024 * 1024) { upload.fail(t.fileInvalid); return }
          const body = new FormData()
          body.set('purpose', 'transfer_proof')
          body.set('file', file)
          void upload.run('upload', async () => {
            setUploaded(await sessionRequest<Evidence>('files/', locale, { method: 'POST', body }))
          }, { success: t.filePending })
        }} />
        {fileName && <bdi>{fileName}</bdi>}
        {upload.pending && <StatusMessage tone="pending">{t.filePending}</StatusMessage>}
        {upload.feedback && !upload.feedback.success && <FormStatus {...upload.feedback} />}
        {ready && <StatusMessage tone="success">{t.fileReady}</StatusMessage>}
        {evidence && !ready && (evidence.state !== 'pending' || expiredFile === evidence.id) && <FormStatus message={t.fileInvalid} />}
        {evidence?.state === 'pending' && expiredFile !== evidence.id && (waitingFor === evidence.id ?
          <button type="button" className="button button-secondary" onClick={() => {
            setWaitingFor(undefined)
            setChecked({ ...evidence })
          }}>{t.checkFile}</button> : <StatusMessage tone="pending">{t.filePending}</StatusMessage>)}
      </fieldset>
      <FormStatus {...submit.feedback} />
      <SubmitButton pending={submit.pending} disabled={upload.pending || (!ready && !submit.unconfirmed)}>{submit.unconfirmed ? t.retry : t.submit}</SubmitButton>
    </form>
  </section>
}

export function TopupDetailPage() {
  const t = useMoneyCopy()
  const { id = '' } = useParams()
  return <MoneyFrame title={t.topupDetails} back><TopupDetailContent key={id} id={id} /></MoneyFrame>
}

function TopupDetailContent({ id }: { id: string }) {
  const { locale } = usePreferences()
  const { state } = useLocation()
  const t = useMoneyCopy()
  const read = useMoneyRead<TopupDetail>(`topups/${id}/`, locale)
  if (read.isError || !read.data) return <ReadState error={read.error} retry={() => void read.refetch()} />
  const data = read.data
  return <div className="money-detail-grid">
    <section className="money-card money-detail">
      {state?.submitted && data.state === 'submitted' && <StatusMessage tone="success">{t.topupSent}</StatusMessage>}
      <TopupSummary data={data} />
      {data.review_status && <StatusMessage tone="pending">{data.review_status === 'customer_confirmation_required'
        ? t.topupNeedsCustomer : t.topupWaitingForRecord}</StatusMessage>}
    </section>
    <div className="money-card"><ProofViewer id={id} proof={data.proof} refresh={async () => (await read.refetch()).data?.proof ?? null} /></div>
  </div>
}

export function TopupSummary({ data }: { data: TopupDetail }) {
  const t = useMoneyCopy()
  const stage = ['approved', 'rejected', 'corrected'].includes(data.state) ? 2 : data.state === 'submitted' ? 0 : 1
  return <>
    <div className="money-detail-header"><div><p>{t.requested}</p><h2><Money value={data.requested_minor} unit={data} /></h2></div><State value={data.state} /></div>
    <Timeline stage={stage} labels={t.topupStages} state={data.state} />
    <dl className="money-facts">
      <div><dt>{t.reference}</dt><dd><bdi>{data.submitted_reference}</bdi></dd></div>
      <div><dt>{t.created}</dt><dd><DateTime value={data.created_at} /></dd></div>
      {data.verified_minor && <div><dt>{t.verified}</dt><dd><Money value={data.verified_minor} unit={data} /></dd></div>}
      {data.closed_at && <div><dt>{t.closed}</dt><dd><DateTime value={data.closed_at} /></dd></div>}
      {data.reversed_minor && <div><dt>{t.reversed}</dt><dd><Money value={data.reversed_minor} unit={data} /></dd></div>}
      {data.correction_remainder_minor && data.correction_remainder_minor !== '0' && <div><dt>{t.remainder}</dt><dd><Money value={data.correction_remainder_minor} unit={data} /></dd></div>}
    </dl>
    {data.rejection_reason && <StatusMessage tone="error"><bdi>{data.rejection_reason}</bdi></StatusMessage>}
  </>
}

export function NewRefundPage() {
  const t = useMoneyCopy()
  return <MoneyFrame title={t.withdraw} intro={t.refundIntro} back><RefundReview /></MoneyFrame>
}

function RefundReview({ refund, presetAmount }: { refund?: RefundDetail; presetAmount?: string }) {
  const { locale } = usePreferences()
  const identity = useIdentityDetails(locale)
  if (identity.isError || !identity.data) return <ReadState error={identity.error} retry={() => void identity.refetch()} />
  return <RefundReviewForm refund={refund} presetAmount={presetAmount} owner={identity.data.id} />
}

function RefundReviewForm({ refund, owner, presetAmount }: { refund?: RefundDetail; owner: number; presetAmount?: string }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const navigate = useNavigate()
  const balance = useMoneyRead<Balance>('wallet/', locale, !refund)
  const [preview, setPreview] = useState<Preview>()
  const [expired, setExpired] = useState(false)
  const [recovery, setRecovery] = useState<PendingRefund | undefined>(() => readRefundRecovery(owner, refund?.id))
  const [authorizationRecovery, setAuthorizationRecovery] = useState(
    () => refund ? undefined : readRefundRecovery(owner, 'authorization'),
  )
  const load = useFinancialAction()
  const confirm = useFinancialAction()
  const verification = useFinancialAction()
  const expiry = preview?.expires_at ?? preview?.authorization_expires_at
  useEffect(() => {
    if (!expiry) return
    const timeout = window.setTimeout(() => setExpired(true), Math.max(0, Date.parse(expiry) - Date.now()))
    return () => window.clearTimeout(timeout)
  }, [expiry])
  if (!refund && (balance.isError || !balance.data)) return <ReadState error={balance.error} retry={() => void balance.refetch()} />
  const unit = refund ?? balance.data
  if (!unit || unit.exponent === null || !unit.currency) return <FormStatus message={t.noCurrency} />
  const { exponent, currency } = unit
  function review(body?: object) {
    setPreview(undefined)
    setExpired(false)
    void load.run('preview', async () => {
      setPreview(await moneyPost<Preview>(refund ? `refunds/${refund.id}/preview/` : 'refunds/preview/', locale, body))
    })
  }
  function sendRefund(previewId?: string) {
    const id = recovery?.preview ?? previewId
    if (!id) return
    void confirm.run(id, async (key) => {
      const pending = recovery ?? { key, preview: id }
      saveRefundRecovery(owner, refund?.id, pending)
      setRecovery(pending)
      const path = refund ? `refunds/${refund.id}/consent/` : 'refunds/'
      const action = refund ? 'consent' : 'request'
      try {
        const result = await refundWrite(path, locale, action, { preview_id: pending.preview }, pending.key, !!recovery)
        if (refund) setPreview(undefined)
        else navigate(`${walletPath}/refunds/${result.id}`, { replace: true, state: { requested: true } })
      } catch (error) {
        if (isUncertain(error) || (recovery && error instanceof RequestError && [401, 403, 429].includes(error.status))) throw error
        setRecovery(undefined)
        saveRefundRecovery(owner, refund?.id)
        throw error
      }
      setRecovery(undefined)
      saveRefundRecovery(owner, refund?.id)
    }, { recover: true, success: refund ? t.updatedDestination : t.refundSent })
  }
  function authorizeRefund(previewId?: string) {
    const preview_id = authorizationRecovery?.preview ?? previewId
    if (!preview_id) return
    void verification.run(preview_id, async (key) => {
      const pending = authorizationRecovery ?? { key, preview: preview_id }
      saveRefundRecovery(owner, 'authorization', pending)
      setAuthorizationRecovery(pending)
      try {
        const request = await moneyPost<DestinationReview>('refund-destination-reviews/authorize/', locale, { preview_id })
        navigate(`${walletPath}/refunds/reviews/${request.id}`, { replace: true, state: { verificationSent: true } })
      } catch (error) {
        if (isUncertain(error) || (authorizationRecovery && error instanceof RequestError && [401, 403, 429].includes(error.status))) throw error
        setAuthorizationRecovery(undefined)
        saveRefundRecovery(owner, 'authorization')
        throw error
      }
      setAuthorizationRecovery(undefined)
      saveRefundRecovery(owner, 'authorization')
    }, { recover: true })
  }
  if (refund && !recovery && !confirm.feedback && !refund.parts.some((part) => part.state === 'needs_consent')) return null
  if (recovery) return <section className="money-card money-form-card">
    {!confirm.feedback?.message && <StatusMessage tone="pending">{confirm.pending ? t.pendingAction : t.uncertain}</StatusMessage>}
    <FormStatus {...confirm.feedback} />
    <SubmitButton type="button" pending={confirm.pending} onClick={() => sendRefund()}>{t.resumeRefund}</SubmitButton>
  </section>
  if (authorizationRecovery) return <section className="money-card money-form-card">
    {!verification.feedback?.message && <StatusMessage tone="pending">{verification.pending ? t.pendingAction : t.uncertain}</StatusMessage>}
    <FormStatus {...verification.feedback} />
    <SubmitButton type="button" pending={verification.pending} onClick={() => authorizeRefund()}>{t.resumeAuthorization}</SubmitButton>
  </section>
  if (refund && !refund.parts.some((part) => part.state === 'needs_consent')) {
    return <section className="money-card"><FormStatus {...confirm.feedback} /></section>
  }
  return <section className="money-card money-form-card">
    {refund ? <button className="button button-secondary" type="button" disabled={load.pending || confirm.pending || !!confirm.unconfirmed} onClick={() => review()}>
      {load.pending ? t.pendingAction : t.previewAgain}</button> : presetAmount ?
      <SubmitButton pending={load.pending} disabled={confirm.pending || verification.pending || !!verification.unconfirmed} type="button"
        onClick={() => review({ amount_minor: presetAmount })}>{t.preview}</SubmitButton> :
      <form className="account-form" onSubmit={(event) => {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        const amount_minor = parseMoney(String(form.get('amount') ?? ''), exponent)
        if (!amount_minor) { load.fail(t.amountInvalid); setPreview(undefined); return }
        review({ amount_minor })
      }}>
        <p>{t.available} <Money unit={unit} value={balance.data!.available_minor} /></p>
        <fieldset className="money-fieldset" disabled={load.pending || confirm.pending || verification.pending || !!confirm.unconfirmed || !!verification.unconfirmed}>
          <AmountField label={`${t.amount} (${currency})`} />
          <SubmitButton pending={load.pending}>{t.preview}</SubmitButton>
        </fieldset>
      </form>}
    {!load.feedback?.success && <FormStatus {...load.feedback} />}
    {preview && <div className="money-preview">
      <div className="money-detail-header"><div><p>{t.requested}</p><h2><Money value={preview.amount_minor} unit={preview} /></h2></div></div>
      <ul className="money-parts">
        {preview.parts.map((part) => <li key={part.source_id}>
          <div><strong>{t.destination}</strong><bdi>{part.masked_destination}</bdi></div><Money value={part.amount_minor} unit={preview} />
        </li>)}
      </ul>
      {preview.state === 'needs_review' ? <>
        <StatusMessage tone="pending">{t.needsReview} {t.unverified} <Money value={preview.unverified_minor} unit={preview} /></StatusMessage>
        <p>{t.refundAuthorizationHelp}</p>
        {expiry && <p className="money-expiry"><Clock3 size={16} aria-hidden="true" />{t.previewExpiry} <DateTime value={expiry} /></p>}
        {expired && !verification.unconfirmed && <FormStatus message={t.stale} />}
        <SubmitButton type="button" pending={verification.pending}
          disabled={!preview.authorization_preview_id || expired}
          onClick={() => authorizeRefund(preview.authorization_preview_id ?? undefined)}>{t.authorizeRefund}</SubmitButton>
        <Link to={`${walletPath}/refunds`}>{t.refunds}</Link>
        <FormStatus {...verification.feedback} />
      </> : <>
        {!refund && <p>{t.refundHold}</p>}
        {expiry && <p className="money-expiry"><Clock3 size={16} aria-hidden="true" />{t.previewExpiry} <DateTime value={expiry} /></p>}
        {expired && !confirm.unconfirmed && <FormStatus message={t.stale} />}
        <SubmitButton pending={confirm.pending} disabled={(!confirm.unconfirmed && expired) || load.pending} onClick={() => {
          const preview_id = preview.preview_id
          if (!preview_id) return
          if (!confirm.unconfirmed && expiry && Date.parse(expiry) <= Date.now()) { setExpired(true); return }
          sendRefund(preview_id)
        }} type="button">{confirm.unconfirmed ? t.retry : refund ? t.agreeUpdated : t.agree}</SubmitButton>
      </>}
    </div>}
    <FormStatus {...confirm.feedback} />
  </section>
}

export function RefundDetailPage() {
  const t = useMoneyCopy()
  const { id = '' } = useParams()
  return <MoneyFrame title={t.refundDetails} back><RefundDetailContent key={id} id={id} /></MoneyFrame>
}

function RefundDetailContent({ id }: { id: string }) {
  const { locale } = usePreferences()
  const { state } = useLocation()
  const t = useMoneyCopy()
  const read = useMoneyRead<RefundDetail>(`refunds/${id}/`, locale)
  if (read.isError || !read.data) return <ReadState error={read.error} retry={() => void read.refetch()} />
  const data = read.data
  return <div className="money-detail-grid">
    <section className="money-card money-detail">
      {state?.requested && data.state === 'requested' && <StatusMessage tone="success">{t.refundSent}</StatusMessage>}
      <RefundSummary data={data} />
      <h2>{t.parts}</h2>
      <ul className="money-parts">
        {data.parts.map((part) => <li key={part.id}>
          <div><strong>{t.destination}</strong><bdi>{part.masked_destination}</bdi>{part.reason && <span><bdi>{part.reason}</bdi></span>}</div>
          <State value={part.state} /><Money value={part.amount_minor} unit={data} />
        </li>)}
      </ul>
    </section>
    <RefundReview refund={data} />
  </div>
}

export function RefundSummary({ data }: { data: Refund }) {
  const t = useMoneyCopy()
  const stage = ['complete', 'partial', 'rejected'].includes(data.state) ? 2 : data.state === 'requested' ? 0 : 1
  return <>
    <div className="money-detail-header"><div><p>{t.requested}</p><h2><Money value={data.amount_minor} unit={data} /></h2></div><State value={data.state} /></div>
    <Timeline stage={stage} labels={t.refundStages} state={data.state} />
    <dl className="money-facts">
      <div><dt>{t.created}</dt><dd><DateTime value={data.created_at} /></dd></div>
      {data.closed_at && <div><dt>{t.closed}</dt><dd><DateTime value={data.closed_at} /></dd></div>}
    </dl>
    {data.state === 'unknown' && <StatusMessage tone="pending">{t.unknownHelp}</StatusMessage>}
  </>
}
