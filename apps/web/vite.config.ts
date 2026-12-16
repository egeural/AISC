import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    cors: false,
    headers: { 'X-Frame-Options': 'DENY' },
    proxy: {
      '/api/v1/': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '^/(health|ready)$': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
  test: { environment: 'jsdom' },
})
