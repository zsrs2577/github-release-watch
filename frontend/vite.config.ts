import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 开发环境：浏览器只访问 Vite，/api 与 /healthz 由 Vite 代理到本地后端。
// 生产环境：由 OpenResty 托管 dist/ 并反代 /api、/healthz（见 docs/PROJECT_INIT.md 第 13 节）。
export default defineConfig({
  plugins: [vue()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/healthz': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})
