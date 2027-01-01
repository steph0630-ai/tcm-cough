import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  // 目录位于符号链接/映射路径（如桌面重定向）时，保留符号链接避免 Vite 根路径不一致导致模块加载失败白屏
  resolve: { preserveSymlinks: true },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true }
    }
  }
})
