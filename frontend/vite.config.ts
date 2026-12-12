import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import type { Plugin } from 'vite'

function rentalEntryHints(): Plugin {
  const routes = {
    cart: '/src/rental/CartPage.tsx',
    assistant: '/src/rental/AssistantPage.tsx',
    packages: '/src/routes/Packages.tsx',
  }
  return {
    name: 'rentiva-rental-entry-hints',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(html, { bundle }) {
        if (!bundle) return html
        const routeAssets: Record<string, string> = {}
        for (const [route, source] of Object.entries(routes)) {
          const entry = Object.values(bundle).find((chunk) => chunk.type === 'chunk' && chunk.facadeModuleId?.endsWith(source))
          if (entry?.type !== 'chunk') continue
          const files = new Set([entry.fileName, ...(entry.viteMetadata?.importedCss ?? [])])
          for (const name of entry.imports) {
            const dependency = bundle[name]
            if (dependency?.type === 'chunk' && !dependency.isEntry) {
              files.add(name)
              for (const css of dependency.viteMetadata?.importedCss ?? []) files.add(css)
            }
          }
          routeAssets[`data-${route}-assets`] = [...files].map((name) => `/${name}`).join(' ')
        }
        const attributes = Object.entries(routeAssets).map(([key, value]) => `${key}="${value}"`).join(' ')
        return html.replace('src="/preload-storefront.js"', `src="/preload-storefront.js" ${attributes}`)
      },
    },
  }
}

export default defineConfig(({ mode }) => {
  const connectedPreview = process.env.RENTIVA_STOREFRONT_PREVIEW === '1'
  const catalogBackend = {
    // Keep the browser Host so Django can verify same-origin CSRF requests through Vite.
    '/api': { target: connectedPreview ? 'http://127.0.0.1:8031' : 'http://127.0.0.1:8000' },
  }

  return {
    plugins: [react(), rentalEntryHints(), {
      name: 'prototype-robots',
      transformIndexHtml(html) {
        return mode === 'prototype' || connectedPreview
          ? html.replace('content="index, follow"', 'content="noindex, nofollow"') : html
      },
    }],
    server: { proxy: catalogBackend },
    preview: { proxy: mode === 'prototype' ? {} : catalogBackend },
  }
})
