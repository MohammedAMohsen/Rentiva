import { useLayoutEffect } from 'react'
import { isPrototype } from './catalog/api'
import { copy } from './copy'
import { usePreferences } from './preferences'

export default function PageMeta({ title, description, noIndex }: {
  title: string
  description?: string
  noIndex?: boolean
}) {
  const { locale } = usePreferences()
  const fallback = copy[locale].heroText
  useLayoutEffect(() => {
    document.title = `${title} · Rentiva`
    document.querySelector('meta[name="description"]')?.setAttribute('content', description || fallback)
    const robots = document.querySelector<HTMLMetaElement>('meta[name="robots"]')
    if (robots) robots.content = isPrototype ? 'noindex, nofollow' : noIndex ? 'noindex, follow' : 'index, follow'
  }, [title, description, fallback, noIndex])
  return null
}
