import { defineConfig } from 'vite';

export default defineConfig({
  base: './',
  build: { chunkSizeWarningLimit: 1200 },
  // Tunel (cloudflared / localtunnel) wchodzi pod losową nazwą hosta, którą Vite domyślnie odrzuca.
  preview: { allowedHosts: ['.trycloudflare.com', '.loca.lt'] },
});
