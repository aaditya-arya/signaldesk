import { defineConfig } from 'vite'
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'

const sourceFiles = directory => readdirSync(directory, { withFileTypes: true }).flatMap(entry => entry.isDirectory() ? sourceFiles(path.join(directory, entry.name)) : [path.join(directory, entry.name)])
const digest = createHash('sha256')
for (const file of [...sourceFiles('src'), 'index.html', 'package-lock.json', 'vite.config.js'].sort()) digest.update(file.replaceAll('\\', '/') + '\0').update(readFileSync(file))
const buildInfo = { id: digest.digest('hex').slice(0, 20), built_at: new Date().toISOString() }

export default defineConfig({
  plugins: [{ name: 'signaldesk-build-identity', generateBundle() { this.emitFile({ type: 'asset', fileName: 'build-info.json', source: JSON.stringify(buildInfo) }) } }],
  esbuild: { jsx: 'automatic' },
  server: { proxy: { '/api': 'http://127.0.0.1:3000' } },
})
