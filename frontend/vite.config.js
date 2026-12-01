import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  optimizeDeps: {
    force: true,
    include: ['three', '@react-three/fiber', '@react-three/drei'],
  },
  server: {
    host: true, // Exposes Vite on 0.0.0.0 so mobile devices on LAN can access the frontend
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:7860',
        // Preserve the browser-facing host for Flask's absolute asset URLs.
        changeOrigin: false,
      },
      '/health': {
        target: 'http://127.0.0.1:7860',
        changeOrigin: false,
      },
    },
  },
})
