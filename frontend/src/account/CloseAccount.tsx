import { useEffect, useId, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { usePreferences } from '../preferences'
import { copy } from '../copy'
import { StatusMessage } from '../feedback'
import { jsonBody, RequestError } from '../requests'
import { accountCopy, closureBlockerCopy } from './copy'
import { describeAccountError, fields, FormError, PasswordField, useAccountForm } from './forms'
import { endLocalSession, finishAccountAction, sessionRequest, useSession } from './session'

type ClosureReview = { eligible: boolean; blockers: string[] }

export default function CloseAccount({ hasPassword }: { hasPassword: boolean }) {
  const t = accountCopy[usePreferences().locale]
  const [open, setOpen] = useState(false)
  return <section className="account-surface account-closure">
    <header><h2>{t.closeAccount}</h2><p className="muted">{t.closeIntro}</p></header>
    <button type="button" className="button button-secondary account-close-button" onClick={() => setOpen(true)}>
      {t.closeAccount}
    </button>
    {open && <ClosureDialog hasPassword={hasPassword} onClose={() => setOpen(false)} />}
  </section>
}

function ClosureDialog({ hasPassword, onClose }: { hasPassword: boolean; onClose: () => void }) {
  const { locale } = usePreferences()
  const t = accountCopy[locale]
  const { version } = useSession()
  const client = useQueryClient()
  const id = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  const cancel = useRef<HTMLButtonElement>(null)
  const form = useAccountForm()
  const queryKey = ['account-closure', version]
  const review = useQuery({
    queryKey,
    queryFn: ({ signal }) => sessionRequest<ClosureReview>('auth/users/closure/', locale, { signal }),
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  })

  useEffect(() => {
    const current = dialog.current
    if (current && !current.open) {
      current.showModal()
      cancel.current?.focus()
    }
  }, [])

  const eligible = review.data?.eligible
  useEffect(() => {
    if (eligible === false && !form.pending) cancel.current?.focus()
  }, [eligible, form.pending])

  const reasons = closureBlockerCopy[locale]
  const blockers = [...new Set(review.data?.blockers.map(
    code => Object.hasOwn(reasons, code) ? reasons[code] : t.closeUnknownBlocker,
  ))]
  const canClose = !review.isFetching && !review.isError && eligible && hasPassword

  return <dialog className="account-closure-dialog" ref={dialog} aria-labelledby={`${id}-title`}
    aria-describedby={`${id}-intro`} onClose={onClose} onCancel={event => { if (form.pending) event.preventDefault() }}>
    <h2 id={`${id}-title`}>{t.closeAccount}</h2>
    <p className="muted" id={`${id}-intro`}>{t.closeConfirmation}</p>
    <form className="account-form" onSubmit={event => {
      if (!canClose) {
        event.preventDefault()
        return
      }
      const confirmation = event.currentTarget
      form.submit(event, async data => {
        try {
          await sessionRequest('auth/users/me/', locale, jsonBody('DELETE', fields(data, 'current_password')))
        } catch (error) {
          const update = closureConflict(error)
          if (!update) throw error
          confirmation.reset()
          client.setQueryData(queryKey, update)
          return
        }
        endLocalSession()
        finishAccountAction('closed')
      })
    }}>
      {review.isFetching ? <StatusMessage tone="pending">{t.closeReviewing}</StatusMessage>
        : review.isError ? <StatusMessage tone="error">{describeAccountError(review.error, t).text}</StatusMessage>
          : eligible === false ? <div className="account-closure-reasons">
            <StatusMessage tone="error">{blockers.length > 1 ? t.closeBlocked : blockers[0] ?? t.closeUnknownBlocker}</StatusMessage>
            {blockers.length > 1 && <ul>{blockers.map(reason => <li key={reason}>{reason}</li>)}</ul>}
          </div> : !hasPassword ? <StatusMessage tone="info">{t.closeSetPassword}</StatusMessage>
            : <PasswordField current label={t.currentPassword} name="current_password" error={form.error} />}
      {canClose && <FormError error={form.error} />}
      <div className="account-closure-actions">
        <button type="button" ref={cancel} className="button button-secondary" disabled={form.pending}
          onClick={() => dialog.current?.close()}>{t.cancel}</button>
        {canClose && <button type="submit" className="button account-close-confirm" disabled={form.pending}>
          {form.pending ? copy[locale].loading : t.closeAction}
        </button>}
        {(review.isError || eligible === false) && !review.data?.blockers.includes('account_closure_unavailable') &&
          <button type="button" className="button button-secondary" disabled={review.isFetching}
            onClick={() => { void review.refetch() }}>{t.retry}</button>}
      </div>
    </form>
  </dialog>
}

function closureConflict(error: unknown): ClosureReview | undefined {
  if (!(error instanceof RequestError)) return
  if (error.code === 'account_closure_unavailable') return { eligible: false, blockers: [error.code] }
  if (error.code !== 'account_closure_blocked') return
  const body = error.body as { blockers?: unknown }
  const blockers = Array.isArray(body.blockers) ? body.blockers.filter(code => typeof code === 'string') : []
  return { eligible: false, blockers }
}
