import { useId, useState } from 'react'
import type { ComponentProps, FormEvent } from 'react'
import { ArrowRight, Eye, EyeOff } from 'lucide-react'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { RequestError } from '../requests'
import { accountCopy } from './copy'
import { StatusMessage } from '../feedback'

type Texts = typeof accountCopy.en
type Message = { text: string; field?: string }

const fieldMessages: Record<string, keyof Texts> = {
  first_name: 'invalidName', last_name: 'invalidName', email: 'invalidEmail',
  password: 'invalidPassword', new_password: 'invalidPassword',
  current_password: 'incorrectPassword', re_password: 'mismatch', re_new_password: 'mismatch',
  phone: 'invalidPhone', organization_name: 'invalidOrganization',
}

export function describeAccountError(error: unknown, t: Texts, fallback: keyof Texts = 'failed'): Message {
  if (!(error instanceof RequestError)) return { text: t.failed }
  if (error.status === 429) return { text: t.throttled }
  if (error.code === 'account_inactive') return { text: t.inactive }
  if (error.code === 'account_disabled') return { text: t.disabled }
  if (error.status >= 500 || error.code === 'csrf_failed') return { text: t.failed }
  const fields = error.body
  if (error.status === 400 && fields && typeof fields === 'object') {
    const field = Object.keys(fields).find((name) => Object.hasOwn(fieldMessages, name))
    if (field) return { text: t[fieldMessages[field]], field }
  }
  if (fallback === 'expired' && [400, 403, 404].includes(error.status)) return { text: t.expired }
  if (error.status === 401 && fallback === 'credentials') return { text: t.credentials }
  return { text: t[fallback] }
}

export function useAccountForm(fallback?: keyof Texts) {
  const t = accountCopy[usePreferences().locale]
  const [result, setResult] = useState<{ pending?: boolean; done?: boolean; error?: Message }>({})
  async function run(action: () => Promise<unknown>) {
    if (result.pending) return false
    setResult({ pending: true })
    try {
      await action()
      setResult({ done: true })
      return true
    } catch (error) {
      setResult({ error: describeAccountError(error, t, fallback) })
      return false
    }
  }
  function submit(event: FormEvent<HTMLFormElement>, action: (values: FormData) => Promise<unknown>) {
    event.preventDefault()
    const form = event.currentTarget
    const values = new FormData(form)
    void run(() => action(values))
  }
  return { ...result, submit }
}

export function AccountField({ label, error, hint, ...input }: ComponentProps<'input'> & {
  label: string; error?: Message; hint?: string
}) {
  const t = accountCopy[usePreferences().locale]
  const id = useId()
  const [visible, setVisible] = useState(false)
  const password = input.type === 'password'
  const invalid = error?.field === input.name ? error?.text : undefined
  return <div className="account-field">
    <label htmlFor={id}>{label}</label>
    <div className="account-input field-shell">
      <input {...input} id={id} type={visible ? 'text' : input.type} aria-invalid={invalid ? true : undefined}
        aria-describedby={invalid ? `${id}-error` : hint ? `${id}-hint` : undefined} />
      {password && <button type="button" className="password-toggle"
        aria-label={`${visible ? t.hidePassword : t.showPassword} · ${label}`} aria-controls={id}
        onClick={() => setVisible(!visible)}>{visible ? <EyeOff size={19} /> : <Eye size={19} />}</button>}
    </div>
    {invalid ? <small className="field-error" id={`${id}-error`} role="alert">{invalid}</small>
      : hint && <small id={`${id}-hint`} className="muted">{hint}</small>}
  </div>
}

export function EmailField({ label, error, ...props }: ComponentProps<'input'> & { label: string; error?: Message }) {
  return <AccountField label={label} name="email" type="email" dir="ltr" autoCapitalize="none"
    autoComplete="email" spellCheck={false} maxLength={254} required error={error} {...props} />
}

export function PasswordField({ label, current, error, name, hint }: {
  label: string; current?: boolean; error?: Message; name: string; hint?: string
}) {
  return <AccountField label={label} name={name} type="password" dir="ltr" autoCapitalize="none"
    autoComplete={current ? 'current-password' : 'new-password'} spellCheck={false}
    required minLength={current ? undefined : 10} error={error} hint={hint} />
}

export function SubmitButton({ children, pending, arrow = false }: { children: string; pending?: boolean; arrow?: boolean }) {
  const { locale } = usePreferences()
  return <button className="button button-primary account-submit" type="submit" disabled={pending}>
    {pending ? copy[locale].loading : children}
    {arrow && !pending && <ArrowRight size={19} className="account-forward" aria-hidden="true" />}
  </button>
}

export function FormError({ error }: { error?: Message }) {
  return error && !error.field && <StatusMessage tone="error">{error.text}</StatusMessage>
}

export function fields(data: FormData, ...names: string[]) {
  return Object.fromEntries(names.map((name) => [name, String(data.get(name) ?? '')]))
}
