import { useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { CheckCircle2, CircleAlert, Clock3, Info, X } from 'lucide-react'
import { copy } from './copy'
import { usePreferences } from './preferences'
import { FeedbackContext } from './useFeedback'
import type { FeedbackTone } from './useFeedback'

const icons = { success: CheckCircle2, error: CircleAlert, pending: Clock3, info: Info }
type Notice = { id: number; tone: FeedbackTone; text: string }
let nextId = 0

export function StatusMessage({ tone, children, announce = true }: {
  tone: FeedbackTone; children: ReactNode; announce?: boolean
}) {
  const Icon = icons[tone]
  return <span className={`status-message feedback-${tone}`} role={announce ? tone === 'error' ? 'alert' : 'status' : undefined}>
    <Icon size={19} aria-hidden="true" /><span>{children}</span>
  </span>
}

function Toast({ notice, dismiss }: { notice: Notice; dismiss: (id: number) => void }) {
  const { locale } = usePreferences()
  const [paused, setPaused] = useState(false)
  useEffect(() => {
    if (paused) return
    const timer = window.setTimeout(() => dismiss(notice.id), 4000)
    return () => window.clearTimeout(timer)
  }, [dismiss, notice, paused])
  return <li className="site-toast" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
    onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
    <button className="site-toast-message" type="button" onClick={() => dismiss(notice.id)}>
      <StatusMessage tone={notice.tone} announce={false}>{notice.text}</StatusMessage>
    </button>
    <button className="site-toast-close" type="button" aria-label={copy[locale].close} onClick={() => dismiss(notice.id)}><X size={19} aria-hidden="true" /></button>
  </li>
}

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [notices, setNotices] = useState<Notice[]>([])
  const [latest, setLatest] = useState<Notice>()
  const dismiss = useCallback((id: number) => setNotices((current) => current.filter((notice) => notice.id !== id)), [])
  const notify = useCallback((tone: FeedbackTone, text: string) => {
    const notice = { id: ++nextId, tone, text }
    setNotices((current) => [...current.filter((entry) => entry.text !== text).slice(-2), notice])
    setLatest(notice)
  }, [])
  return <FeedbackContext.Provider value={notify}>
    {children}
    <div className="sr-only" role="status" aria-atomic="true">{latest && latest.tone !== 'error' && <span key={latest.id}>{latest.text}</span>}</div>
    <div className="sr-only" role="alert" aria-atomic="true">{latest?.tone === 'error' && <span key={latest.id}>{latest.text}</span>}</div>
    <ul className="site-toasts">
      {notices.map((notice) => <Toast key={notice.id} notice={notice} dismiss={dismiss} />)}
    </ul>
  </FeedbackContext.Provider>
}
