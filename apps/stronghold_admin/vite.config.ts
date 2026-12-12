import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

// stronghold_admin: everything under /api goes to portcullis, so the browser sees one origin:
// the SameSite=Strict session cookie works and no CORS is involved.
// xfwd: portcullis trusts X-Forwarded-For only from loopback, so logins are rate-limited per real client.
const apiProxy = {
  '/api': { target: `http://127.0.0.1:${process.env.EMBER_API_PORT ?? 29601}`, xfwd: true },
}

const contentSecurityPolicy = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ')

export default defineConfig({
  // Lazy chunks and CSS url()s resolve against the file that asks, so the app also works under /s/<name>/.
  // index.html keeps "/assets/..." (deep links need it); the route's "Fix page paths" rewrites those.
  experimental: { renderBuiltUrl: (_file, { hostType }) => (hostType === 'html' ? undefined : { relative: true }) },
  plugins: [vue()],
  build: {
    // style.css colors are light-dark() tokens; older targets make the minifier rewrite them
    // into prefers-color-scheme queries, which the theme toggle cannot override.
    cssTarget: ['chrome123', 'firefox120', 'safari17.5'],
  },
  test: { environment: 'jsdom', include: ['src/**/*.test.ts'], restoreMocks: true },
  server: {
    port: Number(process.env.STRONGHOLD_ADMIN_PORT ?? 26504),
    strictPort: true,
    host: '127.0.0.1',
    proxy: apiProxy,
  },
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
