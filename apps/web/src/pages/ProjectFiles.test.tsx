import { expect, it } from 'vitest'
import { allowedPath } from './ProjectFiles'

it('keeps supported relative sources and excludes private and generated paths', () => {
  for (const path of ['src/App.tsx','api/main.py','docs/README.md','package.json']) {
    expect(allowedPath(path)).toBe(true)
  }
  for (const path of ['.env','.git/config.ts','../app.js','credentials.json','src/private-key.ts',
    '/home/app.py','node_modules/react/index.js','token.json','dist/bundle.js','app.exe']) {
    expect(allowedPath(path)).toBe(false)
  }
})
