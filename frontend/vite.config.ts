import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import type { Plugin } from 'vite'

function accountsPreviewOrigin(): Plugin {
  const origin = 'http://localhost:8042'
  return {
    name: 'rentiva-accounts-preview-origin',
    apply: 'serve',
    configureServer(server) {
      // Keep one browser origin for the session, passkeys and mail links.
      server.middlewares.use((request, response, next) => {
        const host = request.headers.host
        if (host === 'localhost:8042') return next()

        const target = request.url?.startsWith('/') ? request.url : '/'
        const path = new URL(origin + target)
        const read = request.method === 'GET' || request.method === 'HEAD'
        const html = request.headers.accept?.includes('text/html')
        const api = path.pathname === '/api' || path.pathname.startsWith('/api/')
        response.setHeader('Cache-Control', 'no-store')

        if (host === '127.0.0.1:8042' && read && html && !api) {
          const destination = new URL(origin)
          destination.pathname = path.pathname
          destination.search = path.search
          response.writeHead(302, { Location: destination.href }).end()
          return
        }

        response.writeHead(421, { 'Content-Type': 'text/plain; charset=utf-8' })
          .end(`Open the Rentiva accounts preview at ${origin}/.\n`)
      })
    },
  }
}

function storefrontEntryHints(): Plugin {
  const routes = {
    home: '/src/routes/Home.tsx',
    cart: '/src/rental/CartPage.tsx',
    assistant: '/src/rental/AssistantPage.tsx',
    packages: '/src/routes/Packages.tsx',
    checkout: '/src/booking/Checkout.tsx',
    bookings: '/src/booking/Bookings.tsx',
    'booking-change': '/src/booking/BookingChange.tsx',
  }
  return {
    name: 'rentiva-storefront-entry-hints',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(html, { bundle }) {
        if (!bundle) return html
        const routeAssets: Record<string, string> = {}
        for (const [route, source] of Object.entries(routes)) {
          const entry = Object.values(bundle).find((chunk) => chunk.type === 'chunk' && chunk.facadeModuleId?.endsWith(source))
          if (entry?.type !== 'chunk') continue
          const files = new Set<string>()
          const pending = [entry.fileName]
          for (const name of pending) {
            const dependency = bundle[name]
            if (files.has(name) || dependency?.type !== 'chunk' || dependency.isEntry) continue
            files.add(name)
            for (const css of dependency.viteMetadata?.importedCss ?? []) files.add(css)
            pending.push(...dependency.imports)
          }
          routeAssets[`data-${route}-assets`] = [...files].map((name) => `/${name}`).join(' ')
        }
        const attributes = Object.entries(routeAssets).map(([key, value]) => `${key}="${value}"`).join(' ')
        const renderer = Object.values(bundle).find(
          (chunk) => chunk.type === 'chunk' && chunk.facadeModuleId?.endsWith('/src/main.tsx'),
        )
        return {
          html: html.replace('src="/preload-storefront.js"', `src="/preload-storefront.js" ${attributes}`),
          tags: renderer?.type === 'chunk' ? [
            { tag: 'link', attrs: { rel: 'modulepreload', crossorigin: true, href: `/${renderer.fileName}` }, injectTo: 'head' },
          ] : [],
        }
      },
    },
  }
}

export default defineConfig(({ mode }) => {
  const preview = process.env.RENTIVA_STOREFRONT_PREVIEW
  const financePreview = preview === '8033'
  const connectedPreview = preview === '1' || preview === '8031' || preview === '8032' || financePreview
  const backendHost = preview === '8032' ? '127.0.0.2' : '127.0.0.1'
  const backendPort = financePreview ? 8033 : preview === '8032' ? 8032 : connectedPreview ? 8031 : 8000
  // Match the storefront document policy so Google's popup fallback can deliver its credential.
  const storefrontHeaders = { 'Cross-Origin-Opener-Policy': 'same-origin-allow-popups' }
  const catalogBackend = {
    // Keep the browser Host so Django can verify same-origin CSRF requests through Vite.
    '/api': { target: `http://${backendHost}:${backendPort}` },
  }

  return {
    define: {
      'import.meta.env.VITE_RENTIVA_CSRF_COOKIE': JSON.stringify(
        financePreview ? 'rentiva_finance_preview_csrf' : preview === '8032' ? 'rentiva_accounts_preview_csrf' : 'csrftoken',
      ),
      'import.meta.env.VITE_RENTIVA_FINANCE_PREVIEW': JSON.stringify(financePreview || preview === '8032'),
      'import.meta.env.VITE_RENTIVA_LOCAL_MAIL': JSON.stringify(
        connectedPreview && process.env.RENTIVA_STOREFRONT_MAIL_DELIVERY !== 'smtp',
      ),
    },
    plugins: [preview === '8032' && accountsPreviewOrigin(), react(), storefrontEntryHints(), {
      name: 'prototype-robots',
      transformIndexHtml(html) {
        return mode === 'prototype' || connectedPreview
          ? html.replace('content="index, follow"', 'content="noindex, nofollow"') : html
      },
    }],
    server: { headers: storefrontHeaders, proxy: catalogBackend },
    preview: { headers: storefrontHeaders, proxy: mode === 'prototype' ? {} : catalogBackend },
  }
})
