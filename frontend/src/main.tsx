import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter } from 'react-router-dom'
import '@fontsource/ibm-plex-sans-arabic/arabic-400.css'
import '@fontsource/ibm-plex-sans-arabic/arabic-600.css'
import './styles.css'
import { App, initialRentalRoutes } from './App'
import { isPrototype, prefetchPackageDetail } from './catalog/api'
import { readLocale, readTheme } from './preferences'
import { startSession } from './account/session'

if (!isPrototype) startSession()

document.documentElement.lang = readLocale()
document.documentElement.dir = readLocale() === 'ar' ? 'rtl' : 'ltr'
document.documentElement.dataset.theme = readTheme()

const client = new QueryClient({
  defaultOptions: {
    queries: { retry: false, staleTime: 0, gcTime: 0, refetchOnWindowFocus: false, networkMode: 'always' },
  },
})

const pathname = window.location.pathname
const packageSlug = /^\/packages\/([A-Za-z0-9_-]{1,80})\/?$/.exec(pathname)?.[1]
if (packageSlug) void prefetchPackageDetail(client, packageSlug, readLocale())

void initialRentalRoutes(pathname).catch(() => ({ failedPath: pathname })).then((initial) => {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <QueryClientProvider client={client}>
        <BrowserRouter>
          <App initial={initial} />
        </BrowserRouter>
      </QueryClientProvider>
    </StrictMode>,
  )
})
