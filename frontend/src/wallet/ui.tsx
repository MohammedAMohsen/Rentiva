import { useCallback, useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Check, ChevronRight, FileImage, Landmark, Wallet } from 'lucide-react'
import { Link, Navigate } from 'react-router-dom'
import BlobImage from '../account/BlobImage'
import { AccountField } from '../account/forms'
import { restoreSession, useSession } from '../account/session'
import { FetchState } from '../catalog/ui'
import { StatusMessage } from '../feedback'
import PageMeta from '../PageMeta'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { formatMinorMoney } from '../rental/api'
import { RequestError, useConnection } from '../requests'
import { isUncertain, proofBlob, referencePattern } from './api'
import type { Currency, Proof, TopupChannel } from './api'
import { moneyCopy } from './copy'
import './wallet.css'

export function useMoneyCopy() {
  return moneyCopy[usePreferences().locale]
}

export function Money({ value, unit, signed, compactUnit }: {
  value: string; unit: { currency: string | null; exponent: number | null }; signed?: boolean; compactUnit?: boolean
}) {
  const { locale } = usePreferences()
  const negative = value.startsWith('-')
  const formatted = formatMinorMoney(value.replace(/^-/, ''), unit.currency, unit.exponent, locale)
  const sign = negative ? '−' : signed && value !== '0' ? '+' : ''
  const text = formatted ? sign + formatted.replace(/[\u061c\u200e\u200f]/g, '') : '—'
  // Keep the formatted amount intact. Only de-emphasize an explicit trailing currency code.
  const suffix = compactUnit && unit.currency && text.endsWith(unit.currency) ? unit.currency : ''
  return <bdi dir="ltr" className="money-value">
    {suffix ? <>{text.slice(0, -suffix.length)}<small>{suffix}</small></> : text}
  </bdi>
}

export function DateTime({ value }: { value: string }) {
  const { locale } = usePreferences()
  return <time dateTime={value}>{new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))}</time>
}

export function State({ value }: { value: string }) {
  const t = useMoneyCopy()
  const tone = ['approved', 'complete', 'verified', 'ready'].includes(value) ? 'positive'
    : ['rejected', 'unknown'].includes(value) ? 'negative' : 'waiting'
  return <span className={`money-state money-state-${tone}`}>{t.states[value as keyof typeof t.states] ?? t.status}</span>
}

export function MoneyFrame({ title, intro, children, finance, back, portalHeading, className = '' }: {
  title: string; intro?: string; children: ReactNode; finance?: boolean; back?: boolean; portalHeading?: boolean; className?: string
}) {
  const t = useMoneyCopy()
  const { status, version } = useSession()
  const online = useConnection()
  const { locale } = usePreferences()
  if (status === 'guest') return <Navigate to={finance ? '/staff/login' : '/login?next=wallet'} replace />
  const Icon = finance ? Landmark : Wallet
  const error = !online ? t.offline : status === 'unavailable' ? t.failed : null
  const active = status === 'active'
  return <div className={`wrap inner-page money-page ${className}`}>
    <PageMeta title={title} noIndex />
    {(!finance || back) && <div className="money-crumb"><Link to={back ? finance ? '/staff/finance' : '/account/wallet' : '/account'}>
      <ArrowLeft size={16} aria-hidden="true" />{back ? finance ? t.backFinance : t.back : locale === 'ar' ? 'الحساب' : 'Account'}
    </Link></div>}
    {!portalHeading && <header className="money-heading">
      <span className="money-emblem"><Icon size={25} aria-hidden="true" /></span>
      <div><h1>{title}</h1>{intro && <p>{intro}</p>}</div>
    </header>}
    {error ? <div className="money-card"><StatusMessage tone="error">{error}</StatusMessage>
      {status === 'unavailable' && online &&
        <button type="button" className="button button-secondary" onClick={() => void restoreSession()}>{t.retry}</button>}
    </div> : !active && <FetchState />}
    {active && <div key={version} hidden={!!error}>{children}</div>}
  </div>
}

export function ReceivingAccount({ channel, currency }: { channel: TopupChannel; currency: string }) {
  const t = useMoneyCopy()
  return <dl className="money-facts">
    <div><dt>{t.institution}</dt><dd><bdi>{channel.institution_name}</bdi></dd></div>
    <div><dt>{t.beneficiary}</dt><dd><bdi>{channel.beneficiary}</bdi></dd></div>
    <div><dt>{t.account}</dt><dd><bdi dir="ltr">{channel.receiving_account}</bdi></dd></div>
    <div><dt>{t.currency}</dt><dd><bdi>{currency}</bdi></dd></div>
  </dl>
}

export function moneyError(error: unknown, t: ReturnType<typeof useMoneyCopy>) {
  if (!(error instanceof RequestError)) return t.failed
  switch (error.code) {
    case 'staff_verification_required':
    case 'staff_action_verification_required':
    case 'staff_action_cancelled': return t.staffVerificationCancelled
    case 'commercial_operations_disabled': return t.topupClosed
    case 'transfer_already_verified': return t.alreadyVerified
    case 'topup_channel_changed': return t.channelChanged
    case 'topup_correction_changed': return t.correctionChanged
    case 'topup_account_institution_changed': return t.accountInstitutionChanged
    case 'insufficient_funds': return t.insufficient
    case 'refund_review_ready': return t.destinationReviewReady
    case 'refund_authorization_pending': return t.refundAuthorizationAlreadyPending
    case 'refund_already_requested': return t.refundAlreadyRequested
    case 'refund_match_reference_used': return t.matchReferenceUsed
    case 'refund_channel_unavailable': return t.channel
    case 'file_not_ready': return t.fileInvalid
  }
  if (error.status === 403) return t.forbidden
  if (error.status === 404) return t.notFound
  if (error.status === 409) return t.stale
  if (error.status === 429) return t.limited
  if (error.status === 400 || error.status === 413 || error.status === 422) return t.invalid
  return t.failed
}

export function ReadState({ error, retry }: { error?: Error | null; retry?: () => void }) {
  const t = useMoneyCopy()
  return error ? <div className="money-card money-read">
    <StatusMessage tone="error">{moneyError(error, t)}</StatusMessage>
    {retry && <button type="button" className="button button-secondary" onClick={retry}>{t.retry}</button>}
  </div> : <FetchState />
}

export function Pagination({ page, change, data }: {
  page: number; change: (page: number) => void; data: { next: string | null; previous: string | null }
}) {
  const t = useMoneyCopy()
  if (!data.previous && !data.next) return null
  return <nav aria-label={t.page} className="money-pages">
    <button type="button" className="button button-secondary" disabled={!data.previous} onClick={() => change(page - 1)}>{t.previous}</button>
    <span>{t.page} {page}</span>
    <button type="button" className="button button-secondary" disabled={!data.next} onClick={() => change(page + 1)}>{t.next}</button>
  </nav>
}

export function TransactionLink({ to, label, value, unit, state, date }: {
  to: string; label: ReactNode; value: string; unit: Currency; state: string; date?: string
}) {
  return <Link className="money-row" to={to}>
    <span className="money-row-name"><strong>{label}</strong>{date && <DateTime value={date} />}</span>
    <State value={state} /><Money value={value} unit={unit} /><ChevronRight size={18} aria-hidden="true" className="money-arrow" />
  </Link>
}

export function Timeline({ stage, labels, state }: { stage: number; labels: string[]; state: string }) {
  return <ol className="money-timeline">
    {labels.map((label, index) => <li key={label} aria-current={stage === index ? 'step' : undefined}>
      <span className="money-step" data-done={index < stage}>{index < stage ? <Check size={13} aria-hidden="true" /> : index + 1}</span>
      <span>{label}</span>{stage === index && <State value={state} />}
    </li>)}
  </ol>
}

export function ReferenceField({ label, name, defaultValue, required = true, readOnly, hint }: {
  label: string; name: string; defaultValue?: string; required?: boolean; readOnly?: boolean; hint?: string
}) {
  const id = useId()
  return <label className="account-field" htmlFor={id}><span>{label}</span>
    <input id={id} name={name} dir="ltr" spellCheck={false} autoComplete="off" pattern={referencePattern.replace('/', '\\/')}
      defaultValue={defaultValue} required={required} readOnly={readOnly} maxLength={120}
      aria-describedby={hint ? `${id}-hint` : undefined} />
    {hint && <small className="muted" id={`${id}-hint`}>{hint}</small>}
  </label>
}

export function AmountField({ label, defaultValue, readOnly, required = true }: {
  label: string; defaultValue?: string; readOnly?: boolean; required?: boolean
}) {
  return <AccountField label={label} name="amount" inputMode="decimal" dir="ltr" autoComplete="off" maxLength={24} defaultValue={defaultValue} readOnly={readOnly} required={required} />
}

export function FormStatus({ message, success }: { message?: string; success?: boolean }) {
  return message ? <StatusMessage tone={success ? 'success' : 'error'}>{message}</StatusMessage> : null
}

export function useFinancialAction() {
  const t = useMoneyCopy()
  const client = useQueryClient()
  const { version } = useSession()
  const busy = useRef(false)
  const [pending, setPending] = useState(false)
  const [feedback, setFeedback] = useState<{ message: string; success?: boolean }>()
  const [unconfirmed, setUnconfirmed] = useState<string>()
  const operation = useRef<{ signature: string; key: string } | undefined>(undefined)
  async function run(signature: string, execute: (key: string) => Promise<void | string>, options?: {
    recover?: boolean; success?: string
  }) {
    if (busy.current || (unconfirmed && unconfirmed !== signature)) return
    busy.current = true
    setPending(true)
    setFeedback(undefined)
    if (operation.current?.signature !== signature) operation.current = { signature, key: crypto.randomUUID() }
    try {
      const message = await execute(operation.current.key)
      operation.current = undefined
      setUnconfirmed(undefined)
      setFeedback({ message: message ?? options?.success ?? t.saved, success: true })
    } catch (error) {
      const uncertain = options?.recover && isUncertain(error)
      setUnconfirmed(uncertain ? signature : undefined)
      if (!uncertain) operation.current = undefined
      setFeedback({ message: uncertain ? t.uncertain : moneyError(error, t) })
    } finally {
      busy.current = false
      setPending(false)
      void client.invalidateQueries({ queryKey: ['money', version] })
    }
  }
  return { run, pending, unconfirmed, feedback, fail: (message: string) => setFeedback({ message }) }
}

export function useConfirmationFocus() {
  const trigger = useRef<HTMLElement | null>(null)
  return {
    remember() {
      trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    },
    restore() {
      requestAnimationFrame(() => trigger.current?.focus())
    },
  }
}

export function Confirmation({ children }: { children: ReactNode }) {
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => { panel.current?.focus() }, [])
  return <div className="money-confirm" ref={panel} tabIndex={-1}>{children}</div>
}

export function ProofViewer({ proof, id, refresh }: { proof: Proof | null; id: string; refresh: () => Promise<Proof | null> }) {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const [blob, setBlob] = useState<Blob>()
  const load = async () => {
    setBusy(true)
    setError(false)
    try {
      let descriptor = proof
      if (!descriptor || Date.parse(descriptor.expires_at) <= Date.now()) descriptor = await refresh()
      if (!descriptor) throw new Error()
      try {
        setBlob(await proofBlob(descriptor, id, locale))
      } catch (error) {
        if (!(error instanceof RequestError) || error.status !== 404) throw error
        const updated = await refresh()
        if (!updated) throw error
        setBlob(await proofBlob(updated, id, locale))
      }
    } catch {
      setError(true)
    } finally {
      setBusy(false)
    }
  }
  const hide = useCallback(() => setBlob(undefined), [])
  return <section className="money-proof">
    <h2><FileImage size={19} aria-hidden="true" />{t.receipt}</h2>
    {!proof && !blob ? <p>{t.noProof}</p> : blob ? <>
      <BlobImage blob={blob} alt={t.receipt} onError={() => { hide(); setError(true) }} />
      <button type="button" className="button button-secondary" onClick={hide}>{t.hideProof}</button>
    </> : <button type="button" className="button button-secondary" disabled={busy} onClick={() => void load()}>{busy ? t.pendingAction : t.openProof}</button>}
    {error && <FormStatus message={t.noProof} />}
  </section>
}

export function SubmitButton({ children, pending, disabled, type = 'submit', onClick }: {
  children: string; pending?: boolean; disabled?: boolean; type?: 'submit' | 'button'; onClick?: () => void
}) {
  const { locale } = usePreferences()
  return <button className="button button-primary account-submit" type={type} disabled={pending || disabled} onClick={onClick}>
    {pending ? copy[locale].loading : children}
  </button>
}
