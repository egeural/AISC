// @vitest-environment node
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, it } from 'vitest'
import ts from 'typescript'

it('type-checks the exact offline allowlisted component without executing it', () => {
  const template = readFileSync('../api/app/fixtures/WorkoutSummary.tsx.in', 'utf8')
  const source = template.replaceAll('__COMPONENT__', 'WorkoutSummary')
  const filename = resolve('WorkoutSummary.tsx')
  const options = {
    strict: true, noEmit: true, skipLibCheck: true, types: ['react'],
    jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
  }
  const host = ts.createCompilerHost(options)
  const read = host.readFile
  host.readFile = path => path === filename ? source : read(path)
  const program = ts.createProgram([filename], options, host)
  expect(program.getSourceFile(filename)?.text).toBe(source)
  expect(ts.getPreEmitDiagnostics(program).map(d => d.messageText)).toEqual([])
})
