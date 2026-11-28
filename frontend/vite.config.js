import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

// https://vitejs.dev/config/
// Ports come from the ROOT .env (shared with the backend/engine) so all three services stay in sync:
//   FRONTEND_PORT -> this dev server, PORT -> the Express backend that /api is proxied to.
export default defineConfig(({ mode }) => {
  const rootEnv = loadEnv(mode, path.resolve(__dirname, '..'), '')
  const frontendPort = Number(rootEnv.FRONTEND_PORT || 3000)
  const backendUrl = rootEnv.BACKEND_URL || `http://localhost:${rootEnv.PORT || 5000}`

  return {
    plugins: [react()],
    server: {
      port: frontendPort,
      strictPort: true, // fail loudly instead of silently moving to another port
      proxy: {
        '/api': {
          target: backendUrl,
          changeOrigin: true
        }
      }
    }
  }
})
