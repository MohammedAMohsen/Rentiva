import { useLayoutEffect, useId, useRef } from 'react'
import type { ReactNode } from 'react'
import { TriangleAlert, Wallet } from 'lucide-react'
import './confirmation-dialog.css'

export default function ConfirmationDialog({ title, description, confirm, dismiss, disabled, busy, intent = 'danger', children, onConfirm, onDismiss }: {
  title: string; description: string; confirm?: string; dismiss: string; disabled?: boolean; busy?: boolean
  intent?: 'primary' | 'danger'
  children?: ReactNode; onConfirm: () => void; onDismiss: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const keep = useRef<HTMLButtonElement>(null)
  const id = useId()
  useLayoutEffect(() => {
    const current = dialog.current
    if (!current) return
    current.showModal()
    keep.current?.focus()
    return () => current.close()
  }, [])
  const Icon = intent === 'primary' ? Wallet : TriangleAlert
  return <dialog ref={dialog} className="confirmation-dialog" aria-labelledby={id} aria-describedby={`${id}-description`}
    onCancel={(event) => { event.preventDefault(); if (!busy) onDismiss() }}>
    <div className={`confirmation-dialog-title confirmation-title-${intent}`}><Icon size={24} aria-hidden="true" /><h2 id={id}>{title}</h2></div>
    <p id={`${id}-description`}>{description}</p>
    {children}
    <div className="confirmation-dialog-actions">
      <button ref={keep} type="button" className="button button-secondary" disabled={busy} onClick={onDismiss}>{dismiss}</button>
      {confirm && <button type="button" className={`button ${intent === 'primary' ? 'button-primary' : 'confirmation-danger'}`} disabled={disabled || busy} onClick={onConfirm}>{confirm}</button>}
    </div>
  </dialog>
}
