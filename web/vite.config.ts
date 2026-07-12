import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// The daemon's Origin guard only trusts its own port, so the dev proxy
// rewrites the Origin header that would otherwise carry the vite port.
const daemon = { host: '127.0.0.1', port: 33769 };
const origin = { Origin: `http://localhost:${daemon.port}` };

export default defineConfig({
  plugins: [react()],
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
