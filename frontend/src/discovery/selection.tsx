import { createContext, useContext, useState } from 'react'
import type { Dispatch, ReactNode, SetStateAction } from 'react'
import { Check, Columns2 } from 'lucide-react'
import { NavLink, useLocation } from 'react-router-dom'
import { dateParams, localText, queryString } from '../catalog/api'
import type { Equipment } from '../catalog/api'
import { usePreferences } from '../preferences'
import { copy } from '../copy'
import { discoveryCopy } from './copy'
import './discovery.css'

export const comparisonLimit = 10
export type ComparisonItem = Pick<Equipment, 'slug' | 'names'>
const Comparison = createContext<{
  items: ComparisonItem[]
  setItems: Dispatch<SetStateAction<ComparisonItem[]>>
} | null>(null)

export function ComparisonProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ComparisonItem[]>([])
  return <Comparison.Provider value={{ items, setItems }}>{children}</Comparison.Provider>
}

export function useComparison() {
  const context = useContext(Comparison)
  if (!context) throw new Error('ComparisonProvider is missing.')
  return context
}

export function CompareToggle({ item, placement = 'card' }: { item: ComparisonItem; placement?: 'card' | 'detail' }) {
  const { items, setItems } = useComparison()
  const { locale } = usePreferences()
  const t = discoveryCopy[locale]
  const selected = items.some(({ slug }) => slug === item.slug)
  const atLimit = !selected && items.length >= comparisonLimit
  const detail = placement === 'detail'
  const Icon = selected && !detail ? Check : Columns2
  const label = detail ? t.compareThis : t.compareItem

  function toggle() {
    setItems((previous) => {
      if (previous.some(({ slug }) => slug === item.slug)) return previous.filter(({ slug }) => slug !== item.slug)
      if (previous.length >= comparisonLimit) return previous
      return [...previous, { slug: item.slug, names: item.names }]
    })
  }

  return (
    <button className="comparison-toggle" type="button" aria-pressed={selected}
      aria-label={detail ? `${label}: ${localText(item.names, locale)}` : `${label} ${localText(item.names, locale)}`}
      disabled={atLimit} title={atLimit ? t.compareLimit : undefined} onClick={toggle}>
      <Icon size={detail ? 16 : 15} aria-hidden="true" />{label}
    </button>
  )
}

export function CompareLink() {
  const { items } = useComparison()
  const { locale } = usePreferences()
  const t = discoveryCopy[locale]
  const location = useLocation()
  const onComparison = location.pathname === '/equipment/compare'
  const params = new URLSearchParams(location.search)
  const state = location.state as { catalogSearch?: string } | null
  const catalogSearch = location.pathname === '/equipment' ? params.toString() : state?.catalogSearch ?? ''
  const count = new Intl.NumberFormat(locale).format(items.length)
  const search = onComparison ? location.search : queryString({
    ...dateParams(params),
    models: items.map(({ slug }) => slug).join(','),
  })
  return (
    <NavLink className="header-compare-link"
      to={`/equipment/compare${search}`} state={{ catalogSearch }}>
      <Columns2 size={15} aria-hidden="true" />
      <span>{copy[locale].compare}</span>
      {items.length > 0 && <span className="comparison-count" aria-live="polite">
        <span className="sr-only">{t.selected} </span>{count}
      </span>}
    </NavLink>
  )
}
