import path from 'node:path'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'
import { resolveApiTarget, stripApiPrefix } from './src/proxy.ts'

// 결정 C (ii): 같은 출처 `/api` 접두를 개발 서버 프록시가 벗겨 백엔드로 넘긴다.
// 대상 주소는 VITE_API_TARGET (기본 http://localhost:8000, web/.env.example).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = resolveApiTarget(env)
  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: { '@': path.resolve(import.meta.dirname, 'src') },
    },
    build: {
      // 이전 산출물 지우기는 셸 명령이 아니라 Vite 옵션으로 한다 (Mac·Windows 공통).
      emptyOutDir: true,
    },
    server: {
      fs: { allow: ['.', '../app/db/event_type_labels.json'] },
      proxy: {
        '/api': {
          target,
          changeOrigin: true,
          // changeOrigin 이 Host 를 대상으로 바꾸므로, 백엔드의 Origin 검사(P9b 결정 T)가 원래 호스트를
          // X-Forwarded-Host 로 읽게 한다 (P9b 사실 14).
          xfwd: true,
          rewrite: stripApiPrefix,
        },
      },
    },
    test: {
      environment: 'jsdom',
      globals: true,
      // afterEach 를 등록 순서대로 돌린다 — test-setup 의 cleanup()(언마운트·밀린 effect 비움)이
      // 파일의 vi.unstubAllGlobals() 보다 먼저 돌게 한다(기본 stack 은 반대라 Toaster effect 가 스텁 뒤에 돌았다).
      sequence: { hooks: 'list' },
      setupFiles: ['./src/test-setup.ts'],
      include: ['src/**/*.test.{ts,tsx}'],
    },
  }
})
