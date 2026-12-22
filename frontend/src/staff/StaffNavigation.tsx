import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { ChevronDown, type LucideIcon } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { usePreferences } from '../preferences'

type Item = { to: string; label: string; icon: LucideIcon; end?: boolean }

export default function StaffNavigation({ items, title, secondary = false }: {
  items: Item[]; title: string; secondary?: boolean
}) {
  const { locale } = usePreferences()
  const { pathname } = useLocation()
  const root = useRef<HTMLElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const popover = useRef<HTMLDivElement>(null)
  const restoreLink = useRef<string | null>(null)
  const panelId = useId()
  const [open, setOpen] = useState(false)
  const [overflow, setOverflow] = useState<string[]>([])
  const path = pathname.toLowerCase().replace(/\/+$/, '')
  const active = (items.find(item => path === item.to) ?? items
    .filter(item => !item.end && path.startsWith(item.to + '/'))
    .sort((first, second) => second.to.length - first.to.length)[0])?.to
  const more = locale === 'ar' ? 'المزيد' : 'More'
  const signature = JSON.stringify(items.map(({ to, label }) => [to, label]))

  useLayoutEffect(() => {
    const nav = root.current!
    const ruler = nav.querySelector<HTMLElement>('.rv-ruler')!
    const nodes = Array.from(ruler.children) as HTMLElement[]
    const menu = nodes.pop()!
    let alive = true
    function fit() {
      if (!alive) return
      const room = nav.clientWidth
      const gap = parseFloat(getComputedStyle(nav).columnGap) || 0
      const total = nodes.reduce((sum, link) => sum + link.offsetWidth + gap, -gap)
      const hidden: string[] = []
      if (nodes.length > 1 && total > room - 2) {
        const pinned = nodes.find(node => node.dataset.url === active) ?? nodes[0]
        let left = room - pinned.offsetWidth - menu.offsetWidth - gap - 2
        for (const node of nodes) {
          if (node === pinned) continue
          left -= node.offsetWidth + gap
          if (left < 0) hidden.push(node.dataset.url!)
        }
      }
      if (!hidden.length) {
        const focus = document.activeElement
        if (focus === trigger.current || popover.current?.contains(focus)) {
          restoreLink.current = focus?.getAttribute('href') ?? active ?? nodes[0]?.dataset.url ?? null
        }
        setOpen(false)
      }
      // Measure in layout pixels. The host already applies --site-density.
      const bar = nav.parentElement!
      const delta = (bar.clientWidth - nav.clientWidth) / 2 - nav.offsetLeft
      const center = !secondary && !hidden.length && room - total > 2 * Math.abs(delta)
      nav.style.setProperty('--rv-shift', center ? delta + 'px' : '0px')
      setOverflow(previous => previous.join('|') === hidden.join('|') ? previous : hidden)
    }
    const observer = new ResizeObserver(fit)
    observer.observe(nav)
    observer.observe(ruler)
    void document.fonts.ready.then(fit)
    fit()
    return () => { alive = false; observer.disconnect() }
  }, [active, signature, secondary, locale])

  useEffect(() => {
    if (!open) return
    function outside(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])

  const visible = items.filter(item => !overflow.includes(item.to))
  const extra = items.filter(item => overflow.includes(item.to))
  const expanded = open && extra.length > 0
  useLayoutEffect(() => {
    if (extra.length || !restoreLink.current) return
    const link = Array.from(root.current?.querySelectorAll<HTMLAnchorElement>(':scope > a') ?? [])
      .find(item => item.getAttribute('href') === restoreLink.current)
    restoreLink.current = null
    link?.focus({ preventScroll: true })
  }, [extra.length])
  useLayoutEffect(() => {
    if (!expanded) return
    const box = popover.current!
    function place() {
      box.style.translate = 'none'
      const rect = box.getBoundingClientRect()
      const dx = Math.min(0, window.innerWidth - 12 - rect.right) + Math.max(0, 12 - rect.left)
      box.style.translate = dx / (rect.width / box.offsetWidth) + 'px'
    }
    place()
    box.querySelector('a')?.focus({ preventScroll: true })
    window.addEventListener('resize', place)
    return () => window.removeEventListener('resize', place)
  }, [expanded, overflow])

  const link = ({ to, label, icon: Icon }: Item) => <Link key={to} className="rv-link" to={to}
    aria-current={to === active ? 'page' : undefined} onClick={() => setOpen(false)}>
    <Icon size={18} aria-hidden="true" /><span>{label}</span>
  </Link>
  return <nav ref={root} aria-label={title} className={secondary ? 'rv-nav rv-secondary' : 'rv-nav rv-primary'}
    onBlur={e => { if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setOpen(false) }}
    onKeyDown={e => {
      if (e.key === 'Escape' && expanded) {
        e.preventDefault()
        setOpen(false)
        trigger.current?.focus()
        return
      }
      if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(e.key)) return
      const panel = popover.current
      const links = Array.from(panel ? panel.querySelectorAll<HTMLElement>('a') :
        e.currentTarget.querySelectorAll<HTMLElement>(':scope > a, :scope > button'))
      const index = links.indexOf(document.activeElement as HTMLElement)
      if (index < 0) return
      const forward = e.key === 'ArrowDown' || e.key === (locale === 'ar' ? 'ArrowLeft' : 'ArrowRight')
      e.preventDefault()
      links[e.key === 'Home' ? 0 : e.key === 'End' ? links.length - 1 :
        (index + links.length + (forward ? 1 : -1)) % links.length].focus()
    }}>
    <div aria-hidden="true" className="rv-ruler">
      {items.map(({ to, label, icon: Icon }) => <span key={to} data-url={to} className="rv-link">
        <Icon size={18} /><span>{label}</span></span>)}
      <span className="rv-link rv-more">{more}<ChevronDown size={15} /></span>
    </div>
    {visible.map(link)}
    {extra.length > 0 && <button type="button" className="rv-link rv-more" ref={trigger}
      aria-controls={expanded ? panelId : undefined} aria-expanded={expanded} onClick={() => setOpen(!open)}>
      {more}<ChevronDown size={15} aria-hidden="true" />
    </button>}
    {expanded && <div id={panelId} ref={popover} className="rv-pop">
      <strong>{secondary ? (locale === 'ar' ? 'تبويبات أخرى' : 'Other tabs') :
        (locale === 'ar' ? 'أقسام أخرى' : 'Other sections')}</strong>
      {extra.map(link)}
    </div>}
  </nav>
}
