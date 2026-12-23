import { resolve } from 'node:path'
import { defineConfig } from 'vitest/config'

// Jah's web app. Built files (dist/) and installed ones (node_modules/) are never committed.
// Pages: index.html (the shell; on `npm run dev` it runs on the mock daemon) and
// the dev pages under src/dev/.
export default defineConfig({
  build: {
    target: 'es2022',
    // Served from 127.0.0.1 only; the editor (Tiptap, ProseMirror) is most of the size.
    chunkSizeWarningLimit: 1500,
    rollupOptions: {
      input: {
        index: resolve(__dirname, 'index.html'),
        writer: resolve(__dirname, 'src/dev/writer.html'),
        renderers: resolve(__dirname, 'src/dev/renderers.html'),
      },
    },
  },
  test: {
    include: ['src/**/*.test.ts'],
    environment: 'node',
  },
})
