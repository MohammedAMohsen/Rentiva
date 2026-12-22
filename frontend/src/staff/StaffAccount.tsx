import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { ArrowLeft, Check, ChevronRight, Globe2, Monitor, Moon, Palette, Sun, UserRound, X } from 'lucide-react'
import SignOutButton from '../account/SignOutButton'
import { copy } from '../copy'
import { themes, usePreferences } from '../preferences'

const icons = { system: Monitor, light: Sun, dark: Moon }
type Panel = 'main' | 'language' | 'appearance'

export default function StaffAccount({ signedIn }: { signedIn: boolean }) {
  const { locale, theme, pending, setLocale, setTheme } = usePreferences()
  const t = copy[locale]
  const [panel, show] = useState<Panel | null>(null)
  const id = useId()
  const container = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const back = useRef<HTMLButtonElement>(null)
  const language = useRef<HTMLButtonElement>(null)
  const appearance = useRef<HTMLButtonElement>(null)
  const last = useRef<'language' | 'appearance'>('language')
  const title = panel === 'language' ? t.languageName : panel === 'appearance' ? t.preferences : 'Rentiva Settings'
  function close() {
    show(null)
    trigger.current?.focus()
  }
  useLayoutEffect(() => {
    if (panel === 'main') (last.current === 'language' ? language : appearance).current?.focus({ preventScroll: true })
    else if (panel) back.current?.focus({ preventScroll: true })
  }, [panel])
  useEffect(() => {
    if (!panel) return
    function outside(event: PointerEvent) {
      if (!container.current?.contains(event.target as Node)) show(null)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [panel])

  return <div className="rv-account" ref={container} onKeyDown={e => {
    if (e.key !== 'Escape' || !panel) return
    e.stopPropagation()
    if (panel === 'main') close()
    else show('main')
  }} onBlur={e => { if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) show(null) }}>
    <button className="header-tool rv-account-button" type="button" ref={trigger} aria-label={t.accountMenu}
      aria-expanded={!!panel} aria-controls={panel ? id : undefined}
      onClick={() => { last.current = 'language'; show(panel ? null : 'main') }}>
      <span><UserRound size={20} strokeWidth={1.8} aria-hidden="true" /></span>
    </button>
    {panel && <section id={id} className="account-panel" aria-label={title}>
      <div className="account-panel-title">
        {panel !== 'main' && <button type="button" ref={back} className="icon-button back-icon"
          aria-label={t.previous} onClick={() => show('main')}><ArrowLeft size={19} /></button>}
        <h2><bdi>{title}</bdi></h2>
        <button type="button" className="icon-button close-preferences" aria-label={t.close}
          onClick={close}><X size={19} /></button>
      </div>
      {panel === 'main' ? <>
        {(['language', 'appearance'] as const).map(key => {
          const lang = key === 'language'
          const Icon = lang ? Globe2 : Palette
          return <button type="button" className="preference-row" key={key} ref={lang ? language : appearance}
            onClick={() => { last.current = key; show(key) }}>
            <span className="preference-icon"><Icon size={19} aria-hidden="true" /></span>
            <span className="preference-label"><strong>{lang ? t.languageName : t.preferences}</strong>
              <small>{lang ? (locale === 'ar' ? 'العربية' : 'English') : t[theme]}</small></span>
            <ChevronRight className="forward" size={17} aria-hidden="true" />
          </button>
        })}
        {signedIn && <div className="account-menu-footer">
          <SignOutButton className="account-menu-exit" to="/staff/login" onSignedOut={() => show(null)} />
        </div>}
      </> : <fieldset className="preference-options" aria-busy={pending || undefined}>
        <legend className="sr-only">{title}</legend>
        {panel === 'language' ? (['ar','en'] as const).map(value =>
          <label className="preference-row" key={value}>
            <input type="radio" name="staff-locale" checked={locale === value} aria-disabled={pending}
              onChange={() => { if (!pending) setLocale(value) }} />
            <strong lang={value}>{value === 'ar' ? 'العربية' : 'English'}</strong>
            {value === locale && <Check size={19} className="selection-check" aria-hidden="true" />}
          </label>) : themes.map(value => {
          const Icon = icons[value]
          return <label className="preference-row" key={value}>
            <input type="radio" name="staff-theme" checked={theme === value} aria-disabled={pending}
              onChange={() => { if (!pending) setTheme(value) }} />
            <span className={`preference-icon preview-${value}`}><Icon size={19} aria-hidden="true" /></span>
            <span className="preference-label"><strong>{t[value]}</strong><small>{t.themeHints[value]}</small></span>
            {value === theme && <Check size={19} className="selection-check" aria-hidden="true" />}
          </label>
        })}
      </fieldset>}
    </section>}
  </div>
}
