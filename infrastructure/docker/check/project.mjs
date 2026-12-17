// Parse virtual files only. Never resolve project modules, scripts or plugins.
import ts from 'typescript'
import { readFileSync } from 'node:fs'
for (const [name, text] of Object.entries(JSON.parse(readFileSync(0, 'utf8')))) {
  if (/\.json$/i.test(name)) JSON.parse(text)
  if (/\.(?:[mc]?js|jsx|tsx?)$/i.test(name)) {
    const file = ts.createSourceFile(name, text, ts.ScriptTarget.Latest)
    if (file.parseDiagnostics.length) process.exit(1)
  }
}
console.log('PASS')
