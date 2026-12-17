// Virtual input only. No emit, evaluation, project config or plugin loading.
import ts from 'typescript'
import { readFileSync } from 'node:fs'

const code = readFileSync(0, 'utf8')
const file = '/check/Component.tsx'
const options = {
  noEmit: true, strict: true, skipLibCheck: true, types: ['react'],
  typeRoots: ['/check/node_modules/@types'],
  target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext,
  moduleResolution: ts.ModuleResolutionKind.Bundler, jsx: ts.JsxEmit.ReactJSX,
}
const host = ts.createCompilerHost(options)
const read = host.readFile
host.readFile = path => path === file ? code : read(path)
const program = ts.createProgram([file], options, host)
const source = program.getSourceFile(file)
let jsx = false
let invalid = /@ts-|<reference\s|dangerouslySetInnerHTML/.test(code)
function inspect(node) {
  if (ts.isJsxElement(node) || ts.isJsxSelfClosingElement(node)) jsx = true
  if (ts.isImportDeclaration(node) && node.moduleSpecifier.text !== 'react') invalid = true
  if (ts.isExportDeclaration(node) && node.moduleSpecifier) invalid = true
  if (ts.isCallExpression(node) && node.expression.kind === ts.SyntaxKind.ImportKeyword) invalid = true
  ts.forEachChild(node, inspect)
}
inspect(source)
const exported = source.statements.some(s => ts.isExportAssignment(s) ||
  (ts.isFunctionDeclaration(s) || ts.isVariableStatement(s)) &&
    s.modifiers?.some(m => m.kind === ts.SyntaxKind.ExportKeyword))
const errors = ts.getPreEmitDiagnostics(program)
if (!jsx || !exported || invalid || errors.length) {
  console.log('FAIL', errors[0]?.code ?? 0, errors[0]?.start ?? 0)
} else console.log('PASS')
