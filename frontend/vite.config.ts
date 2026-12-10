import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig(({ mode }) => {
  const connectedPreview = process.env.RENTIVA_STOREFRONT_PREVIEW === '1'
  const catalogBackend = {
    '/api': { target: connectedPreview ? 'http://127.0.0.1:8031' : 'http://127.0.0.1:8000', changeOrigin: true },
  }

  return {
    plugins: [react(), {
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
