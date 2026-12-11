/// <reference types="vitest/config" />
import { createReadStream, statSync } from 'node:fs'
import { extname, resolve, sep } from 'node:path'
import type { Connect, Plugin } from 'vite'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In AWS, CloudFront serves the serving layer under /serving (ADR-0007). Locally, the dev
// and preview servers serve the export of `make dbt-build` from the same path.
const dataDir = resolve(process.env.WORLDVISION_DATA_DIR ?? resolve(import.meta.dirname, '../data'))
const servingDir = resolve(dataDir, 'serving')

const serveServing: Connect.NextHandleFunction = (req, res, next) => {
  let file: string
  try {
    const url = new URL(req.url ?? '/', 'http://localhost')
    file = resolve(servingDir, '.' + decodeURIComponent(url.pathname))
  } catch {
    res.statusCode = 400
    res.end()
    return
  }
  if (!file.startsWith(servingDir + sep)) {
    res.statusCode = 403
    res.end()
    return
  }
  let size: number
  try {
    const stat = statSync(file)
    if (!stat.isFile()) throw new Error('not a file')
    size = stat.size
  } catch {
    res.statusCode = 404
    res.end()
    return
  }
  res.setHeader(
    'Content-Type',
    extname(file) === '.json' ? 'application/json' : 'application/octet-stream',
  )
  res.setHeader('Content-Length', String(size))
  res.setHeader('Cache-Control', 'no-cache')
  createReadStream(file).on('error', next).pipe(res)
}

function servingLayer(): Plugin {
  return {
    name: 'worldvision-serving',
    configureServer(server) {
      server.middlewares.use('/serving', serveServing)
    },
    configurePreviewServer(server) {
      server.middlewares.use('/serving', serveServing)
    },
  }
}

export default defineConfig({
  plugins: [react(), servingLayer()],
  // The end-to-end build and reports are output, not sources to reload on.
  server: {
    watch: { ignored: ['**/dist-e2e/**', '**/playwright-report/**', '**/test-results/**'] },
  },
  build: {
    target: 'es2023',
    sourcemap: true,
    // MapLibre alone is about 1 MB minified; it loads only with the map page.
    chunkSizeWarningLimit: 1200,
  },
  test: {
    include: ['src/**/*.test.ts'],
    environment: 'node',
  },
})
