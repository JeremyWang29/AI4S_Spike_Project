import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({
  plugins: [vue()],
  build: {target: 'es2022'},
  server: {proxy: {'/api': process.env.AI4S_DEV_API_TARGET || 'http://127.0.0.1:8000'}},
})
