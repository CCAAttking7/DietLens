import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
export default defineConfig({plugins:[react()], server: {
  host: '0.0.0.0',
  proxy: { '/api': { target: loadEnv('development', '.', 'DIETLENS_PROXY_TARGET').DIETLENS_PROXY_TARGET || 'http://127.0.0.1:8000', changeOrigin: true } },
}})
