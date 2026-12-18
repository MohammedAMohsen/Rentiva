import { createContext, useContext } from 'react'
import type { Locale } from './copy'

export type Theme = 'system' | 'light' | 'dark'
export const themes: Theme[] = ['system', 'light', 'dark']

export const Preferences = createContext<{
  locale: Locale
  theme: Theme
  stillBanner: boolean
  pending?: boolean
  failed?: boolean
  setLocale: (locale: Locale) => void
  setTheme: (theme: Theme) => void
  setStillBanner: (stillBanner: boolean) => void
}>({ locale: 'ar', theme: 'system', stillBanner: false, setLocale: () => {}, setTheme: () => {}, setStillBanner: () => {} })

export function usePreferences() {
  return useContext(Preferences)
}

export function readLocale(): Locale {
  return localStorage.getItem('rentiva.locale') === 'en' ? 'en' : 'ar'
}

export function readTheme(): Theme {
  const saved = localStorage.getItem('rentiva.theme')
  return saved === 'light' || saved === 'dark' ? saved : 'system'
}
