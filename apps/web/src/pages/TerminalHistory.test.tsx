import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import TerminalHistory from './TerminalHistory'

const task = {
  id: 't', project_id: 'p', employee_id: 'e', project_name: 'Sandbox', employee_name: 'Alex',
  title: 'Component', description: 'Build UI', acceptance_criteria: ['Responsive'],
  version: 4, eligible: true, status: 'pending' as const,
}
const row = {id: 'a', provider: 'Codex', employee: 'Alex', task_version: 4, created_at: '2026-01-01T12:00:00Z', status: 'approved'}

function mount(rows: object[]) {
  const request = vi.fn(async (_url: string, init: RequestInit) => Response.json(init.method ? {} : rows))
  vi.stubGlobal('fetch', request)
  render(<QueryClientProvider client={new QueryClient()}>
    <TerminalHistory task={task} token="test" paused={false}/>
  </QueryClientProvider>)
  return request
}
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('keeps older approvals and cancelled requests visible without allowing review', async () => {
  mount([{...row, task_version: 3}, {...row, id:'b', status:'cancelled'}])
  await screen.findByText('Earlier task version')
  screen.getByText('Cancelled')
  expect(screen.queryByText('Approve and complete')).toBeNull()
})

it('submits the selected session and only explicitly verified criteria', async () => {
  const request = mount([row, {...row, id:'b', provider:'Claude Code'}])
  fireEvent.change(await screen.findByLabelText('Session to review'), {target: {value:'b'}})
  fireEvent.click(screen.getByLabelText('Responsive'))
  fireEvent.change(screen.getByLabelText('Result or revision notes'), {target:{value:'Checked mobile view.'}})
  fireEvent.click(screen.getByText('Approve and complete'))
  await vi.waitFor(() => expect(request).toHaveBeenCalledWith('/api/v1/tasks/t/terminal/b/review',
    expect.objectContaining({method:'POST',body:JSON.stringify({decision:'completed', note:'Checked mobile view.', checks:[0]})})))
})
