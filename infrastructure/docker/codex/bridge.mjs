// One private Responses request. The worker owns the grant and fixed answer.
import { spawn } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { createServer } from 'node:http'
import { createInterface } from 'node:readline'

const { HOME, CODEX_HOME, PATH } = process.env
mkdirSync(CODEX_HOME, { recursive: true })
const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
const prompt = (await input.next()).value
if (!prompt) process.exit(1)
let requested = false
const { promise: started, resolve: turnStarted } = Promise.withResolvers()
setTimeout(() => process.exit(1), 30000).unref()
const server = createServer(async (req, res) => {
  if (requested || req.method !== 'POST' || req.url !== '/v1/responses' || req.headers.authorization) {
    return res.writeHead(403).end()
  }
  requested = true
  let body = ''
  for await (const chunk of req.setEncoding('utf8')) {
    body += chunk
    if (body.length > 524288) process.exit(1)
  }
  const request = JSON.parse(body)
  if (request.model !== 'aisc-offline' || !request.stream || !body.includes(JSON.stringify(prompt).slice(1,-1))) process.exit(1)
  // Only the bridge may originate control frames.
  await started
  console.log('{"type":"mock.request"}')
  const answer = (await input.next()).value
  if (!answer) process.exit(1)
  res.writeHead(200, {'Content-Type':'text/event-stream'})
  function event(type, data) {
    res.write('event: '+type+'\ndata: '+JSON.stringify({type,...data})+'\n\n')
  }
  const response = { id:'resp_offline', status:'in_progress', output:[] }
  const item = {id:'msg_offline',type:'message',role:'assistant',content:[]}
  event('response.created',{response})
  event('response.output_item.added',{output_index:0,item})
  event('response.output_text.delta',{item_id:item.id, output_index:0,content_index:0,delta:answer})
  item.content.push({type:'output_text',text:answer})
  event('response.output_item.done',{output_index:0,item})
  event('response.completed',{response:{...response,status:'completed',output:[item],
    usage:{input_tokens:120,input_tokens_details:{cached_tokens:20},output_tokens:40,
      output_tokens_details:{reasoning_tokens:0},total_tokens:160}}})
  res.end()
})
server.listen(0,'127.0.0.1', () => {
  const endpoint = 'http://127.0.0.1:'+server.address().port+'/v1'
  const cli = spawn('/adapter/node_modules/.bin/codex', [
    '-c','model_provider="mock"',
    '-c',`model_providers.mock={name="Offline",base_url="${endpoint}",wire_api="responses",request_max_retries=0,stream_max_retries=0}`,
    '-c','features.shell_tool=false','-c','web_search="disabled"','-c','approval_policy="never"',
    'exec','--model','aisc-offline','--ephemeral','--json','--sandbox','read-only',
    '--skip-git-repo-check','--output-schema','/adapter/schema.json','-'
  ], { env:{HOME,CODEX_HOME,PATH}, stdio:['pipe','pipe','ignore'] })
  cli.stdin.end(prompt)
  let bytes = 0
  cli.stdout.on('data', chunk => {
    bytes += chunk.length
    if (bytes > 65536) process.exit(1)
  })
  createInterface({input:cli.stdout}).on('line', line => {
    const event = JSON.parse(line)
    if (event.type === 'mock.request') process.exit(1)
    console.log(line)
    if (event.type === 'turn.started') turnStarted()
  })
  cli.on('close', code => {
    server.close()
    process.stdin.destroy()
    process.exitCode = code || !requested ? 1 : 0
  })
})
