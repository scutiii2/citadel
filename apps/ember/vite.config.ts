import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

// Dev in a plain browser only: /api goes to Portcullis, so the browser sees one origin and the session cookie works.
// The Windows app does not use this: it calls the server URL the user enters, with a bearer token.
// xfwd: adds X-Forwarded-For, so Portcullis rate-limits logins per real client, not per proxy.
const portcullis = `http://127.0.0.1:${process.env.EMBER_API_PORT ?? 29601}`
const apiProxy = {
  '/api': { target: portcullis, xfwd: true, ws: true },
  // The plain page a public watch-list link opens.
  '/shared-watch/': { target: portcullis, xfwd: true },
}

// For the built app (`vite preview`). Not on the dev server: HMR needs
// inline scripts and its own websocket. 'unsafe-inline' styles only: Vue
// sets style attributes at runtime.
const contentSecurityPolicy = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https://image.tmdb.org https://images.metahub.space",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ')

// https://vite.dev/config/
const STREAM_TESTS = ['src/features/chat/services/turnStream.test.ts']

export default defineConfig({
  plugins: [vue()],
  build: {
    // style.css colors are light-dark() tokens (the theme toggle sets
    // color-scheme). Below these versions the CSS minifier rewrites them into
    // a prefers-color-scheme query, which the toggle can't override.
    cssTarget: ['chrome123', 'firefox120', 'safari17.5'],
    // The content security policy has no data: source for fonts, so KaTeX's small ones must stay files.
    assetsInlineLimit: (file) => (/\.(woff2?|ttf)$/.test(file) ? false : undefined),
  },
  // `pnpm test`: unit tests sit beside their source as *.test.ts. jsdom gives
  // the stores and components a browser-like document and localStorage.
  // vmThreads makes one jsdom per worker instead of one per file (79 s down to 15 s), but its
  // context has no ReadableStream, so the stream tests keep the default pool.
  test: {
    environment: 'jsdom',
    restoreMocks: true,
    projects: [
      { extends: true, test: { name: 'unit', pool: 'vmThreads', include: ['src/**/*.test.ts'], exclude: STREAM_TESTS } },
      { extends: true, test: { name: 'streams', include: STREAM_TESTS } },
    ],
  },
  server: {
    // Set by the launcher or the environment. strictPort: fail instead of silently
    // moving to the next port, so the launcher's port is always the real one.
    port: Number(process.env.EMBER_DESKTOP_PORT ?? 26506),
    strictPort: true,
    // Explicit IPv4: on Windows "localhost" can bind only [::1], which the
    // launcher's 127.0.0.1 port check would miss.
    host: '127.0.0.1',
    proxy: apiProxy,
    headers: { 'Content-Security-Policy': "img-src 'self' data: blob:; frame-ancestors 'none'" },
  },
  // `vite preview` (the production build) talks to ember_api the same way.
  preview: {
    proxy: apiProxy,
    headers: {
      'Content-Security-Policy': contentSecurityPolicy,
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
      'Referrer-Policy': 'no-referrer',
    },
  },
})
