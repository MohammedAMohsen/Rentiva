import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig(({ mode }) => {
  const catalogBackend = {
    '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
  }

  return {
    plugins: [react()],
    server: { proxy: catalogBackend },
    preview: { proxy: mode === 'prototype' ? {} : catalogBackend },
  }
})
