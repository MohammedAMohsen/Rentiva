import { ShoppingCart, Sparkles } from 'lucide-react'
import { Link, NavLink } from 'react-router-dom'
import { isPrototype, queryString } from '../catalog/api'
import type { DateRange } from '../catalog/api'
import { usePreferences } from '../preferences'
import { useCart } from './api'
import { copy } from '../copy'

export function CartLink() {
  const { locale } = usePreferences()
  const t = copy[locale]
  const cart = useCart()
  if (isPrototype) return null
  const count = cart.data?.lines.length ?? 0
  const formatted = new Intl.NumberFormat(locale).format(count)
  return <NavLink className="account-trigger header-cart" to="/cart" aria-label={count ? t.cartCount(formatted) : t.cart} title={t.cart}>
    <ShoppingCart size={21} strokeWidth={1.75} aria-hidden="true" />
    {count > 0 && <span className="header-cart-count" aria-hidden="true">{formatted}</span>}
  </NavLink>
}

export function AssistantLink({ dates, query, sector, packageSlug }: {
  dates?: Partial<DateRange>; query?: string; sector?: string; packageSlug?: string
}) {
  const { locale } = usePreferences()
  if (isPrototype) return null
  return <Link className="text-link assistant-link" to={`/assistant${queryString({ ...dates, q: query, sector, package: packageSlug })}`}>
    <Sparkles size={17} aria-hidden="true" />{copy[locale].assistant}
  </Link>
}
