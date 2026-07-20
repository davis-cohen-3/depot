import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';
import { defineConfig } from 'vitest/config';

// The daemon's Origin guard only trusts its own port, so the dev proxy
// rewrites the Origin header that would otherwise carry the vite port.
const daemon = { host: '127.0.0.1', port: 33769 };
const origin = { Origin: `http://localhost:${daemon.port}` };

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate', // activate rebuilt shells; the app still asks before reloading
      injectRegister: false, // custom registration forces a cache-bypassing update check
      devOptions: { enabled: false }, // no SW during `vite dev` — keep the /api,/ws proxy clean
      includeAssets: ['favicon.svg', 'apple-touch-icon.png'],
      manifest: {
        name: 'depot',
        short_name: 'depot',
        description: 'Depot agent-session dashboard',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        background_color: '#0d1117',
        theme_color: '#0d1117',
        icons: [
          { src: '/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: '/icon-512.png', sizes: '512x512', type: 'image/png' },
          {
            src: '/icon-512-maskable.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      workbox: {
        // The custom registrar owns when to tell the user. Once an update is found, activate it
        // immediately so the explicit reload button can move to the new shell in one step.
        skipWaiting: true,
        clientsClaim: true,
        // Shell-only precache. The daemon is the network: navigations fall back to the cached
        // shell, but /api and /ws are never cached (a cached WS-typing surface would be wrong).
        globPatterns: ['**/*.{js,css,html}'],
        navigateFallback: '/index.html',
        navigateFallbackDenylist: [/^\/api/, /^\/ws/],
        // Explicit NetworkOnly for the daemon's live surfaces. Match on pathname via a callback:
        // Workbox tests a bare RegExp against the absolute href, so /^\/api\// would never fire.
        runtimeCaching: [
          { urlPattern: ({ url }) => url.pathname.startsWith('/api/'), handler: 'NetworkOnly' },
          { urlPattern: ({ url }) => url.pathname.startsWith('/ws/'), handler: 'NetworkOnly' },
        ],
      },
    }),
  ],
  server: {
    proxy: {
      '/api': {
        target: `http://${daemon.host}:${daemon.port}`,
        changeOrigin: true,
        headers: origin,
      },
      '/ws': {
        target: `ws://${daemon.host}:${daemon.port}`,
        ws: true,
        changeOrigin: true,
        headers: origin,
      },
    },
  },
  test: {
    environment: 'jsdom',
  },
});
