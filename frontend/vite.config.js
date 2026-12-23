import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    watch: { usePolling: process.env.VITE_POLL === '1' },
    proxy: {
      // 명세서 4.1: 개발 중에는 프록시로 같은 출처를 만들어 세션 쿠키·CSRF를 그대로 쓴다.
      // changeOrigin을 끈다: Host가 Vite 주소로 남아야 ALLOWED_HOSTS와 CSRF Origin 검사를 통과한다.
      // 문자열 줄임 형식은 changeOrigin을 켜므로 객체로 쓴다
      '/api': { target: process.env.VITE_API_TARGET || 'http://127.0.0.1:8001', changeOrigin: false },
      // 명세서 4.5: 알림 WebSocket도 같은 출처로 붙여 세션 쿠키로 사용자를 안다
      '/ws': { target: process.env.VITE_API_TARGET || 'http://127.0.0.1:8001', changeOrigin: false, ws: true },
    },
  },
})
