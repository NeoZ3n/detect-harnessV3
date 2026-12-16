import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [
    react(),
    {
      // Vite's license report covers modules, but skips CSS font assets.
      name: 'font-licenses',
      generateBundle() {
        for (const font of ['inter', 'jetbrains-mono']) {
          this.emitFile({
            type: 'asset',
            fileName: 'assets/' + font + '-license.txt',
            source: readFileSync('node_modules/@fontsource-variable/' + font + '/LICENSE'),
          })
        }
      },
    },
  ],
  build: { assetsInlineLimit: 0, license: { fileName: 'assets/licenses.txt' } },
})
