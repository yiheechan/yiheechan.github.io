// Vite 설정: 개발 시 NAS 의 nginx(WEB_PORT)로 프록시 (NVR_TARGET=http://NAS:8080 npm run dev)
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const target = process.env.NVR_TARGET || 'http://127.0.0.1:8080'

export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api': target,
      '/go2rtc': { target, ws: true },
    },
  },
})
