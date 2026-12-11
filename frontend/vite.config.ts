import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Poll on WSL /mnt checkouts, which miss file events.
const onWindowsMount = process.platform === 'linux' && /^\/mnt\/[a-z]\//i.test(process.cwd())

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: process.env.VITE_LOCAL_CHAT === '1' ? {
      '/local-chat': 'http://127.0.0.1:8765',
    } : undefined,
    watch: onWindowsMount ? { usePolling: true } : undefined,
  },
})
