import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// /api is proxied to FastAPI so the UI and API share one origin in dev
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: '127.0.0.1',
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
