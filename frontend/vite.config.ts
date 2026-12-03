import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const { API_PROXY_TARGET } = loadEnv(mode, '.', 'API_PROXY_TARGET')
  const target = API_PROXY_TARGET || 'http://127.0.0.1:8000'
  const proxy = {
    '/api/v1/places': target,
    '/api/v1/admin': target,
    '/api/v1/assistant': target,
  }

  return {
    plugins: [react()],
    server: { port: 5173, strictPort: true, proxy },
    preview: { proxy },
  }
})
