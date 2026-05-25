import { defineConfig } from 'vite'
import path from 'path'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  base: '/',  // 保持与图片URL一致
  server: {
    port: 8888,           // 开发环境也使用8081
    host: '0.0.0.0',
    proxy: {
      '^/api/.*': { // 代理所有以 /api 开头的请求
        target: 'http://localhost:18860', // 后端地址
        changeOrigin: true, // 允许跨域
        rewrite: (path) => path.replace(/^\/api/, ''),
        bypass: null
      },
    }
  },
  plugins: [vue()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
      '~': path.resolve(__dirname, './src') // 可选额外别名
    }
  }
})
