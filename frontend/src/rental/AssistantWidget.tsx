import { useEffect, useRef, useState } from 'react'
import type { ComponentType } from 'react'
import { ArrowUp, Maximize2, MessageCircle, Sparkles, X } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { dateParams, isPrototype, queryString } from '../catalog/api'
import { Forward } from '../catalog/ui'
import { copy } from '../copy'
import PageMeta from '../PageMeta'
import { usePreferences } from '../preferences'
import LoadingState from '../LoadingState'
import { accountCopy } from '../account/copy'
import { restoreSession, useSession } from '../account/session'
import './assistant-widget.css'

export type AssistantChatProps = {
  entrySearch: string
  explicitContext: boolean
  compact: boolean
  visible: boolean
  headerTools: HTMLDivElement | null
}

function pageContext(pathname: string, search: string) {
  const params = new URLSearchParams(search)
  const packageSlug = /^\/packages\/([A-Za-z0-9_-]{1,80})\/?$/.exec(pathname)?.[1]
  return queryString({
    ...dateParams(params),
    package: packageSlug,
    q: pathname === '/equipment' ? params.get('q') ?? undefined : undefined,
    sector: pathname === '/equipment' ? params.get('sector') ?? undefined : undefined,
  })
}

export default function AssistantWidget({ initialChat, initialFailed }: {
  initialChat?: ComponentType<AssistantChatProps>; initialFailed: boolean
}) {
  const { pathname, search, state, key } = useLocation()
  const { status } = useSession()
  const resumed = status === 'active' && state?.openAssistant === true
  const { locale } = usePreferences()
  const t = copy[locale]
  const full = /^\/assistant\/?$/.test(pathname)
  const [openedOn, setOpenedOn] = useState<string | undefined>(() => resumed ? pathname : undefined)
  const [requested, setRequested] = useState(full)
  const [dockEntry, setDockEntry] = useState(() => resumed ? pageContext(pathname, search) : '')
  const [Chat, setChat] = useState(() => initialChat)
  const [failed, setFailed] = useState(false)
  const [lastEntry, setLastEntry] = useState({ pathname, key })
  const [headerTools, setHeaderTools] = useState<HTMLDivElement | null>(null)
  const launcher = useRef<HTMLButtonElement>(null)
  const frame = useRef<HTMLElement>(null)
  const panelOpen = openedOn === pathname && !full
  const visible = (full && !initialFailed) || panelOpen
  const guestOpen = visible && status === 'guest'
  if (pathname !== lastEntry.pathname || key !== lastEntry.key) {
    setLastEntry({ pathname, key })
    if (resumed) {
      setDockEntry(pageContext(pathname, search))
      setOpenedOn(pathname)
    } else if (openedOn && pathname !== lastEntry.pathname) {
      setOpenedOn(undefined)
    }
  }

  useEffect(() => {
    if (status !== 'active' || isPrototype || Chat || failed || initialFailed || (!visible && !requested)) return
    let active = true
    void import('./AssistantPage').then(
      ({ default: Chat }) => { if (active) setChat(() => Chat) },
      () => { if (active) setFailed(true) },
    )
    return () => { active = false }
  }, [Chat, failed, initialFailed, requested, visible, status])

  useEffect(() => {
    if (panelOpen) frame.current?.focus({ preventScroll: true })
  }, [panelOpen])

  if (isPrototype || initialFailed) return null

  const entry = new URLSearchParams({ next: 'assistant', entry: pathname + search, floating: full ? '0' : '1' })
  const account = accountCopy[locale]

  function close() {
    setOpenedOn(undefined)
    launcher.current?.focus()
  }

  function toggle() {
    if (panelOpen) { close(); return }
    setDockEntry(pageContext(pathname, search))
    setRequested(true)
    setOpenedOn(pathname)
  }

  return <div className={full ? 'assistant-surface assistant-surface-full' : 'assistant-surface assistant-dock'}>
    {full && <div className="wrap assistant-page">
      <PageMeta title={t.assistantName} noIndex />
      <div className="breadcrumbs"><Link to="/">{t.home}</Link><Forward /><span>{t.assistantName}</span></div>
    </div>}
    <section id="rentiva-chat" className="assistant-frame" role={panelOpen ? 'dialog' : undefined}
      aria-labelledby="rentiva-chat-title" hidden={!visible} ref={frame} tabIndex={panelOpen ? -1 : undefined}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && panelOpen && !event.defaultPrevented) {
          event.preventDefault()
          close()
        }
      }}>
      <header className="assistant-frame-header">
        <div className="assistant-frame-heading">
          <span className="assistant-frame-mark"><Sparkles size={21} aria-hidden="true" /></span>
          {full ? <h1 id="rentiva-chat-title">{t.assistantName}</h1> : <h2 id="rentiva-chat-title">{t.assistantName}</h2>}
        </div>
        <div className="assistant-frame-actions">
          <div className="assistant-header-tools" ref={setHeaderTools} />
          {!full && <>
            <Link to={`/assistant${dockEntry}`} className="assistant-window-button" aria-label={t.assistantFullPage}
              title={t.assistantFullPage} onClick={() => setOpenedOn(undefined)}><Maximize2 size={18} aria-hidden="true" /></Link>
            <button type="button" className="assistant-window-button" onClick={close}
              aria-label={t.assistantClose} title={t.assistantClose}><X size={21} aria-hidden="true" /></button>
          </>}
        </div>
      </header>
      {guestOpen ? <div className="assistant-shell-state assistant-guest">
        <div className="assistant-guest-art" aria-hidden="true">
          <Sparkles className="assistant-guest-stars" strokeWidth={0.65} />
          <Sparkles className="assistant-guest-stars assistant-guest-stars-small" strokeWidth={0.65} />
        </div>
        <div className="assistant-guest-content">
          <p>
            {locale === 'ar' ? 'بنساعدك تختار المعدّات المناسبة لمشروعك.' : 'Find the right equipment for your project.'}{' '}
            <span>{locale === 'ar' ? 'احكِ لنا شو بتجهّز.' : 'Tell us what you’re planning.'}</span>
          </p>
          <div className="assistant-guest-actions">
            <Link className="button button-primary" to={`/register?${entry}`}>{account.register}</Link>
            <Link className="button button-secondary" to={`/login?${entry}`}>{account.login}</Link>
          </div>
        </div>
      </div> : visible && status === 'unavailable' ? <div className="assistant-shell-state">
        <p role="alert">{t.loadError}</p>
        <button className="button button-secondary" onClick={() => { void restoreSession() }}>{t.retry}</button>
      </div> : status === 'active' && Chat ? <Chat compact={!full} visible={visible} explicitContext={full && Boolean(search)}
        entrySearch={full && search ? search : dockEntry} headerTools={headerTools} />
        : (visible && <div className="assistant-shell-state">
          {failed ? <><p role="alert">{t.loadError}</p><button className="button button-secondary" type="button"
            onClick={() => window.location.reload()}>{t.retry}</button></> : <LoadingState />}
        </div>)}
      {guestOpen && <div className="assistant-guest-composer assistant-composer-field">
        <textarea disabled rows={1} aria-label={t.assistantSignInToChat} placeholder={t.assistantSignInToChat} />
        <button disabled type="button" className="button chat-send" aria-label={t.assistantSend}>
          <ArrowUp size={19} aria-hidden="true" />
        </button>
      </div>}
    </section>
    {!full && <button ref={launcher} className="assistant-launcher" type="button" aria-expanded={panelOpen}
      aria-controls="rentiva-chat" aria-label={panelOpen ? t.assistantClose : t.assistantOpen}
      title={panelOpen ? t.assistantClose : t.assistantOpen} onClick={toggle}>
      {panelOpen ? <X size={24} aria-hidden="true" /> : <MessageCircle size={25} aria-hidden="true" />}
    </button>}
  </div>
}
