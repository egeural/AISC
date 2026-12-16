import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import Simulation from './Simulation'

const task = {
  id: 't', project_id: 'p', employee_id: 'e', project_name: 'Sandbox', employee_name: 'Alex',
  title: 'Component', description: 'Build UI', acceptance_criteria: ['Responsive'],
  version: 4, eligible: true, status: 'pending' as const,
}
const run = {
  id: 'r', task_id: 't', attempt: 1, employee_name: 'Alex', employee_version: 2,
  runtime: 'fake-v1', status: 'queued', created_at: '2026-01-01T12:00:00Z',
  events: [{ sequence: 1, kind: 'execution.queued', message: 'Queued locally', created_at: '2026-01-01T12:00:00Z' }],
}

function mount(request: ReturnType<typeof vi.fn>) {
  vi.stubGlobal('fetch', request)
  render(<QueryClientProvider client={new QueryClient()}>
    <Simulation task={task} token="test" />
  </QueryClientProvider>)
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('queues with a version and hides the action during an active run', async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json([]))
    .mockResolvedValueOnce(Response.json(run))
    .mockImplementation(() => Promise.resolve(Response.json([run])))
  mount(request)
  await screen.findByRole('button', {name: 'Run simulation'})
  await vi.waitFor(() => expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(false))
  fireEvent.click(screen.getByRole('button'))
  await screen.findByText('Queued locally')
  expect(screen.queryByRole('button')).toBeNull()
  expect(request.mock.calls[1][1]).toMatchObject({
    method: 'POST', headers: { 'X-AISC-CSRF': 'test' }, body: '{"version":4}',
  })
})

it('shows past attempts and allows a deliberate rerun', async () => {
  const completed = { ...run, status: 'succeeded' }
  mount(vi.fn().mockResolvedValue(Response.json([{ ...completed, id: 's', attempt: 2 }, completed])))
  await screen.findByText('Run again')
  screen.getByText(/Attempt 1 · succeeded/)
  expect(screen.getAllByText('Queued locally')).toHaveLength(2)
})
