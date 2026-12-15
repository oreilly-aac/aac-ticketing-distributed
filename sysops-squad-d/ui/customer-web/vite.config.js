import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The SPA only ever calls same-origin paths under /svc/...; in production nginx proxies them to
// the domain services. For `npm run dev`, point the same paths at a port-forwarded customer-web.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/svc': { target: process.env.SYSOPS_DEV_PROXY || 'http://localhost:8081', changeOrigin: true },
    },
  },
})
