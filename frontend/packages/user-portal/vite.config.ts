/// <reference types="vitest" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Dev server proxy target: defaults to CloudFront; override in .env.local via
// VITE_DEV_API_PROXY for direct-to-ALB or LocalStack dev.
const DEV_API_PROXY =
  process.env.VITE_DEV_API_PROXY || 'https://d111111abcdef8.cloudfront.net';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: DEV_API_PROXY,
        changeOrigin: true,
        secure: false,
      },
    },
  },
  build: {
    rollupOptions: {
      output: {
        // Guard: isolate monaco (loaded at runtime via CDN by
        // @monaco-editor/react) and diff-viewer into their own chunks.
        // If anyone ever direct-imports `monaco-editor/...` it lands in its
        // own chunk instead of swelling the main bundle.
        manualChunks(id) {
          if (id.includes('node_modules/monaco-editor')) return 'monaco';
          if (id.includes('node_modules/react-diff-viewer')) return 'diff-viewer';
          return undefined;
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
});
