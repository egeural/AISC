import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import Inspection, {InspectionReport} from './Inspection'

const task = {
  id: 't', project_id: 'p', employee_id: 'e', project_name: 'Sandbox', employee_name: 'Alex',
  title: 'Game', description: 'Review', acceptance_criteria: ['Checks'],
  version: 3, eligible: true, status: 'pending' as const,
}
afterEach(() => {cleanup();vi.unstubAllGlobals()})

it('requires fresh consent after changing provider and never submits a filesystem path',async()=>{
  const fetcher=vi.fn(async (url:string, _init:RequestInit) => {
    if(url.endsWith('folder')) return Response.json({token:'selection',folder:'game',files:[{path:'game.js',bytes:12}],skipped:0})
    if(url.endsWith('preview')) return Response.json({prompt:'Review game.js',digest:'checksum'})
    return Response.json({id:'r',status:'running'})
  })
  vi.stubGlobal('fetch',fetcher)
  render(<QueryClientProvider client={new QueryClient()}><Inspection task={task} token="csrf" disabled={false}/></QueryClientProvider>)
  fireEvent.click(screen.getByText(/AISC’de incele/))
  fireEvent.click(screen.getByText('Mac’ten klasör seç'))
  fireEvent.click(await screen.findByLabelText(/game.js/))
  fireEvent.click(screen.getByText('Gönderimi önizle'))
  const send=await screen.findByText('Claude Code ile incelemeyi başlat')
  expect(send.matches(':disabled')).toBe(true)
  fireEvent.click(screen.getByLabelText(/Bu isteğin/))
  fireEvent.click(screen.getByText('Codex'))
  expect(screen.queryByText('Claude Code ile incelemeyi başlat')).toBeNull()
  fireEvent.click(screen.getByText('Gönderimi önizle'))
  const next=await screen.findByText('Codex ile incelemeyi başlat')
  expect(next.matches(':disabled')).toBe(true)
  fireEvent.click(screen.getByLabelText(/Bu isteğin/))
  fireEvent.click(next)
  await vi.waitFor(()=>expect(fetcher).toHaveBeenCalledTimes(4))
  const [path,options]=fetcher.mock.calls[3]
  expect(path).toBe('/api/v1/tasks/t/inspection/send')
  expect(JSON.parse(String(options.body))).toEqual({version:3,token:'selection',paths:['game.js'],provider:'Codex',digest:'checksum',confirm:'SEND'})
})

it('renders replies and changes as text without interpreting executable markup', async()=>{
  const reply='<img src=x onerror="alert(1)">'
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({
    answer:reply,paths:['a.js'],changes:[{kind:'modified',path:'a.js'}],reverted:[],patch:'-old\n+new'
  }))))
  render(<QueryClientProvider client={new QueryClient()}>
    <InspectionReport file={{id:'f',filename:'Report.json',size_bytes:80,sha256:'abc'}}/>
  </QueryClientProvider>)
  await screen.findByText(reply)
  expect(document.querySelector('img')).toBeNull()
  screen.getByText('Değişti')
  screen.getByText(/\+new/)
})
