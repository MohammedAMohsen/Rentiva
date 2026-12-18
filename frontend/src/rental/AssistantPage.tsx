import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowUp, ChevronDown, Sparkles, SquarePen } from 'lucide-react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { dateParams, localText, queryString, useRead } from '../catalog/api'
import { FetchState, Forward } from '../catalog/ui'
import { copy } from '../copy'
import { usePreferences } from '../preferences'
import { useHeadquarters } from '../content/api'
import { sessionRequest } from '../account/session'
import { jsonBody, useConnection } from '../requests'
import { RentalError } from './api'
import type { EquipmentPackage } from './api'
import { AssistantOptions, budgetInMinorUnits, toFacts } from './AssistantOptions'
import type { ChatOptions } from './AssistantOptions'
import { AssistantReply, resultMessage } from './AssistantReply'
import type { BriefError, Review, Suggestion } from './AssistantReply'
import type { AssistantChatProps } from './AssistantWidget'
import { rentalCopy } from './copy'
import './rental.css'
import './assistant-chat.css'

const taskLimit = 600
type Turn = { id: number; text: string; review?: Review; error?: BriefError }

function validSlug(value: string | null) {
  return value && /^[A-Za-z0-9_-]{1,80}$/.test(value) ? value : undefined
}

function isSuggestion(value: unknown): value is Suggestion {
  if (!value || typeof value !== 'object') return false
  const reply = value as Partial<Suggestion>
  const supported = (reply.mode === 'groq' || reply.mode === 'claude') && reply.contract === 'assistant-catalog-v1'
    || reply.mode === 'local_fake' && reply.contract === 'assistant-local-v1'
  return supported && Array.isArray(reply.items) && Array.isArray(reply.questions)
}

function earlierRequests(turns: Turn[], latest: string) {
  const earlier: string[] = []
  let remaining = taskLimit - Array.from(latest).length
  const project = turns.filter(({ review }) => review && review.suggestion.status !== 'fallback')
  // Keep the original goal along with recent corrections within the shared bound.
  const history = project.length > 4 ? [project[0], ...project.slice(-3)] : project
  for (const { text, review } of history.reverse()) {
    if (remaining <= 0) break
    const bounded = Array.from(text).slice(0, remaining)
    earlier.push(bounded.join('').trim())
    remaining -= bounded.length
    if (review?.suggestion.project_changed) break
  }
  return earlier.filter(Boolean)
}

function readContext(search: string) {
  const params = new URLSearchParams(search)
  const { start_date, end_date } = dateParams(params)
  return {
    search,
    sector: validSlug(params.get('sector')),
    packageSlug: validSlug(params.get('package')),
    options: {
      query: (params.get('q') ?? '').slice(0, 150), start: start_date ?? '', end: end_date ?? '',
      budget: '', owned: [], required: [],
    } satisfies ChatOptions,
  }
}

export default function Chat({ entrySearch, explicitContext, compact, visible, headerTools }: AssistantChatProps) {
  const { locale } = usePreferences()
  const t = rentalCopy[locale]
  const sendLabel = copy[locale].assistantSend
  const [context, setContext] = useState(() => readContext(entrySearch))
  const [options, setOptions] = useState<ChatOptions>(context.options)
  const [optionsOpen, setOptionsOpen] = useState(false)
  const [draft, setDraft] = useState('')
  const online = useConnection()
  const [turns, setTurns] = useState<Turn[]>([])
  const [contextStart, setContextStart] = useState(0)
  const [session, setSession] = useState<string>()
  const [busy, setBusy] = useState<'sending' | 'ending'>()
  const [message, setMessage] = useState<BriefError>()
  const [announcement, setAnnouncement] = useState('')
  const scrollArea = useRef<HTMLDivElement>(null)
  const composer = useRef<HTMLTextAreaElement>(null)
  const optionsToggle = useRef<HTMLButtonElement>(null)
  const optionsHeading = useRef<HTMLHeadingElement>(null)
  const focusComposerNext = useRef(false)
  const turnId = useRef(0)
  const { sector, packageSlug } = context
  const pack = useRead<EquipmentPackage>(`catalog/packages/${encodeURIComponent(packageSlug ?? '')}/`, visible && Boolean(packageSlug))
  const hq = useHeadquarters(visible)
  const currency = hq.data?.currency
  if (entrySearch !== context.search && !busy && (explicitContext || (!turns.length && !draft && options === context.options))) {
    const next = readContext(entrySearch)
    setContext(next)
    setOptions(next.options)
    setSession(undefined)
    setContextStart(turns.length)
  }
  const { query, start, end, budget, owned, required } = options
  const keyFor = (value: ChatOptions) => JSON.stringify([value, locale, value.budget.trim() ? currency?.code : undefined])
  const optionKey = keyFor(options)
  const dates = start && end && end >= start ? { start_date: start, end_date: end } : undefined
  const browse = `/equipment${queryString({ ...dates, q: query.trim(), sector })}`
  const packageVersion = pack.data?.current_version
  const disabled = Boolean(!online || busy || (packageSlug && !packageVersion))
  const showOptions = !compact && optionsOpen
  const hasChat = Boolean(turns.length || draft || session)

  useEffect(() => {
    const area = scrollArea.current
    if (visible && area) area.scrollTop = turns.length ? area.scrollHeight : 0
  }, [turns, busy, visible, compact])

  useEffect(() => {
    if (showOptions && visible && message) optionsHeading.current?.focus()
  }, [showOptions, visible, message])

  useEffect(() => {
    if (!busy && visible && focusComposerNext.current) {
      focusComposerNext.current = false
      composer.current?.focus({ preventScroll: true })
    }
  }, [busy, visible])

  function closeOptions() {
    setOptionsOpen(false)
    optionsToggle.current?.focus()
  }

  function finishTurn(id: number, result: { review: Review } | { error: BriefError }) {
    setTurns((previous) => previous.map((turn) => turn.id === id ? { ...turn, ...result } : turn))
    setAnnouncement('review' in result
      ? [result.review.suggestion.reply || resultMessage(result.review.suggestion, t),
        result.review.suggestion.next_question].filter(Boolean).join(' ')
      : t[result.error])
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void send(draft.trim(), true)
  }

  async function send(text: string, fromComposer: boolean) {
    if (!text || disabled) return
    setMessage(undefined)
    const ownedFacts = toFacts(owned)
    const requiredFacts = toFacts(required)
    const budgetMinor = currency ? budgetInMinorUnits(budget.trim(), currency.exponent) : undefined
    const invalid = (start || end) && !dates ? 'datesInvalid' : !ownedFacts || !requiredFacts ? 'factsInvalid'
      : budget.trim() && budgetMinor === undefined ? 'budgetInvalid' : undefined
    if (invalid) {
      setMessage(invalid)
      setOptionsOpen(true)
      return
    }

    setBusy('sending')
    setAnnouncement(t.suggesting)
    const id = turnId.current++
    setTurns((previous) => [...previous, { id, text }])
    if (fromComposer) setDraft('')
    else focusComposerNext.current = true
    const activeTurns = turns.slice(contextStart)
    const previous = activeTurns.slice().reverse().find(({ review }) => review && review.suggestion.status !== 'fallback')?.review?.suggestion
    const previousQuestion = previous?.next_question
      || (previous?.code === 'details_required' && /[?؟]$/.test(previous.reply ?? '') ? previous.reply : undefined)
    const body = {
      session_id: session, task: text, earlier_requests: earlierRequests(activeTurns, text),
      previous_question: previousQuestion,
      query: query.trim() || undefined,
      sector, package: packageSlug, ...dates,
      ...(budgetMinor === undefined ? {} : { budget_minor: budgetMinor, currency: currency?.code }),
      owned: owned.length ? [{ specifications: ownedFacts }] : [], required_specs: requiredFacts, language: locale,
    }
    function restore(result?: Suggestion) {
      setDraft((current) => current || text)
      const expired = result && ['assistant_session_expired', 'session_ended'].includes(result.code)
      if (expired || result?.project_changed) {
        if (expired) setSession(undefined)
        setContextStart(turns.length + 1)
        const fresh = { ...readContext(''), search: entrySearch }
        setContext(fresh)
        setOptions(fresh.options)
      }
    }
    const signal = AbortSignal.timeout(25_000)
    try {
      const suggestion = await sessionRequest<Suggestion>('assistant/suggestions/', locale, { ...jsonBody('POST', body), signal })
      if (!isSuggestion(suggestion)) {
        restore()
        finishTurn(id, { error: 'assistantUnavailable' })
        return
      }
      if (suggestion.session_id) setSession(suggestion.session_id)
      if (suggestion.status === 'fallback') {
        restore(suggestion)
        finishTurn(id, { review: { suggestion, brief: optionKey, dates, packageVersion } })
        return
      }
      let next = options
      if (suggestion.project_changed) {
        const fresh = { ...readContext(''), search: entrySearch }
        setContext(fresh)
        next = fresh.options
        setContextStart(turns.length)
      }
      const details = suggestion.rental_details
      if (details?.start_date && details.end_date) {
        next = { ...next, start: details.start_date, end: details.end_date }
      }
      if (details?.budget_text) next = { ...next, budget: details.budget_text }
      setOptions(next)
      const period = next.start && next.end ? { start_date: next.start, end_date: next.end } : undefined
      finishTurn(id, { review: { suggestion, brief: keyFor(next), dates: period,
        packageVersion: suggestion.project_changed ? undefined : packageVersion } })
    } catch (error) {
      if (error instanceof RentalError && isSuggestion(error.body)) {
        restore(error.body)
        finishTurn(id, { review: { suggestion: error.body, brief: optionKey, dates, packageVersion } })
      } else {
        restore()
        finishTurn(id, { error: signal.aborted ? 'waitExpired' : error instanceof RentalError && error.status === 400 ? 'assistantInvalid' : 'assistantUnavailable' })
      }
    } finally {
      setBusy(undefined)
    }
  }

  async function newChat() {
    if (busy) return
    setMessage(undefined)
    setBusy('ending')
    try {
      if (session) await sessionRequest('assistant/sessions/end/', locale, { ...jsonBody('POST', { session_id: session }), signal: AbortSignal.timeout(25_000) })
      setSession(undefined)
      setTurns([])
      setContextStart(0)
      setDraft('')
      const next = readContext(entrySearch)
      setContext(next)
      setOptions(next.options)
      setOptionsOpen(false)
      setAnnouncement(t.ended)
      focusComposerNext.current = true
    } catch {
      setMessage('endFailed')
    } finally {
      setBusy(undefined)
    }
  }

  return <div className="assistant-workspace"
    onKeyDown={(event) => {
      if (event.key === 'Escape' && showOptions) {
        event.preventDefault()
        closeOptions()
      }
    }}>
    {headerTools && createPortal(<>
      {!compact && <button type="button" className="assistant-details-toggle" aria-expanded={showOptions}
        aria-controls="assistant-options" ref={optionsToggle} onClick={() => { if (showOptions) closeOptions(); else setOptionsOpen(true) }}>
        {t.chatOptions}<ChevronDown size={15} aria-hidden="true" />
      </button>}
      {hasChat && <button type="button" className="assistant-window-button assistant-new-chat"
        onClick={() => { void newChat() }} disabled={Boolean(busy)} aria-label={t.newChat} title={t.newChat}>
        <SquarePen size={18} aria-hidden="true" />
      </button>}
    </>, headerTools)}
    {!compact && <section id="assistant-options" className="assistant-options" aria-labelledby="assistant-options-title" hidden={!showOptions}>
      {showOptions && <>
        <h2 id="assistant-options-title" className="sr-only" tabIndex={-1} ref={optionsHeading}
          aria-describedby={message ? 'assistant-options-error' : undefined}>{t.chatOptions}</h2>
        {message && <p role="alert" id="assistant-options-error" className="field-error">{t[message]}</p>}
        <AssistantOptions options={options} change={setOptions} packageSlug={packageSlug} currency={currency?.code}
          currencyLoading={hq.isPending} busy={Boolean(busy)} />
      </>}
    </section>}
    <div className="assistant-chat">
      <div className="assistant-transcript" ref={scrollArea} role={compact ? undefined : 'region'}
        aria-label={compact ? undefined : t.chatTranscript} tabIndex={!compact && turns.length > 0 ? 0 : undefined}>
        <p className="sr-only" role="status" aria-atomic="true">{announcement}</p>
        {turns.length === 0 && <div className="assistant-welcome">
          {!compact && <span className="assistant-welcome-mark"><Sparkles size={31} aria-hidden="true" /></span>}
          <h2>{t.chatWelcome}</h2><p className="muted">{t.assistantIntro}</p>
          {!packageSlug && <ul className="assistant-starters">
            {t.chatStarters.map(({ label, message }) => <li key={label}>
              <button type="button" className="chat-starter" onClick={() => {
                setDraft(message)
                composer.current?.focus()
              }}>{label}{!compact && <Forward />}</button>
            </li>)}
          </ul>}
        </div>}
        <ol className="assistant-turns" aria-label={compact ? t.chatTranscript : undefined}>
          {turns.map((turn, index) => <li className="assistant-turn" key={turn.id}>
            <div className="chat-message chat-user">
              <span className="sr-only">{t.chatYou}</span><p dir="auto">{turn.text}</p>
            </div>
            <div className="chat-assistant-row">
              <span className="chat-avatar"><Sparkles size={16} aria-hidden="true" /></span>
              <div className="chat-message chat-assistant">
                <span className="sr-only">{t.assistantTitle}</span>
                {turn.review ? <AssistantReply review={turn.review} currency={currency} packageSlug={packageSlug}
                  latest={index >= contextStart && index === turns.length - 1} busy={Boolean(busy)} currentOptions={turn.review.brief === optionKey}
                  onFollowUp={(text) => { void send(text, false) }} />
                  : turn.error ? <p>{t[turn.error]}</p> : <p className="chat-pending"><span aria-hidden="true" />{t.suggesting}</p>}
              </div>
            </div>
          </li>)}
        </ol>
      </div>

      <form className="assistant-composer" onSubmit={submit}>
        {packageSlug && <div className="assistant-context">
          <span>{t.packageSelection}</span>
          <Link to={`/packages/${packageSlug}`}><bdi>{packageVersion ? localText(packageVersion.labels, locale) : packageSlug}</bdi></Link>
        </div>}
        {pack.isError && packageSlug && <FetchState error={pack.error} retry={() => { void pack.refetch() }} />}
        <div className="assistant-composer-field field-shell">
          <textarea aria-label={t.chatMessage} aria-describedby="assistant-composer-note" ref={composer} maxLength={taskLimit}
            readOnly={busy === 'ending'} rows={1} dir={draft ? 'auto' : undefined} placeholder={turns.length ? t.chatFollowUp : t.taskPlaceholder} value={draft}
            onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                if (!disabled && draft.trim()) event.currentTarget.form?.requestSubmit()
              }
            }} />
          <button type="submit" className="button button-primary chat-send" aria-label={sendLabel} title={sendLabel}
            disabled={disabled || !draft.trim()}><ArrowUp size={19} aria-hidden="true" /></button>
        </div>
        <div className="assistant-composer-meta">
          <p id="assistant-composer-note" className="muted">{compact ? t.compactPrivacyNote : t.doNotShare}</p>
          {!compact && <Link className="text-link" to={browse}>{t.searchInstead}<Forward /></Link>}
        </div>
        {!online && <p role="status" className="field-error">{t.offlineChat}</p>}
        {message && !showOptions && <div className="assistant-composer-error">
          <p role="alert" className="field-error">{t[message]}</p>
          {compact && optionsOpen && message !== 'endFailed' && <Link className="text-link" to="/assistant">
            {t.editChatOptions}<Forward />
          </Link>}
        </div>}
      </form>
    </div>

  </div>
}
