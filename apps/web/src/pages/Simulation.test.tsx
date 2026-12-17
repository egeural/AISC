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

function mount(request: ReturnType<typeof vi.fn>, limit = 0) {
  vi.stubGlobal('fetch', request)
  render(<QueryClientProvider client={new QueryClient()}>
    <Simulation task={{...task, offline_token_limit: limit}} token="test" />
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
  await vi.waitFor(() => expect((screen.getByRole('button', {name: 'Run simulation'}) as HTMLButtonElement).matches(':disabled')).toBe(false))
  fireEvent.click(screen.getByRole('button', {name: 'Run simulation'}))
  await screen.findByText('Queued locally')
  screen.getByRole('button', { name: 'Stop attempt' })
  expect(screen.queryByRole('button', { name: 'Run simulation' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Run isolated fixture' })).toBeNull()
  expect(request.mock.calls[1][1]).toMatchObject({
    method: 'POST', headers: { 'X-AISC-CSRF': 'test' }, body: '{"version":4,"runtime":"fake-v1"}',
  })
})

it('shows past attempts and allows a deliberate rerun', async () => {
  const completed = { ...run, status: 'succeeded' }
  mount(vi.fn().mockResolvedValue(Response.json([{ ...completed, id: 's', attempt: 2 }, completed])))
  await screen.findByText('Run again')
  screen.getByText(/Attempt 1 · succeeded/)
  expect(screen.getAllByText('Queued locally')).toHaveLength(2)
})

it('requests the fixed Docker runtime and displays artifact text without executing markup', async () => {
  const file = {id: 'output', filename: 'WorkoutSummary.tsx', sha256: 'abc', size_bytes: 33}
  const done = { ...run, runtime: 'fixture-v1', status: 'succeeded', artifact: file }
  const source = '<img src=x onerror="alert(1)">'
  const request = vi.fn().mockResolvedValueOnce(Response.json([]))
    .mockResolvedValueOnce(Response.json(done))
    .mockImplementation((url: string) => Promise.resolve(
      url.endsWith('/content') ? new Response(source) : Response.json([done])))
  mount(request)
  const button = screen.getByText('Run isolated fixture')
  await vi.waitFor(() => expect(button.matches(':disabled')).toBe(false))
  fireEvent.click(button)
  fireEvent.click(await screen.findByText('View source'))
  expect((await screen.findByLabelText('WorkoutSummary.tsx')).textContent).toBe(source)
  expect(document.querySelector('img')).toBeNull()
  expect(JSON.parse(request.mock.calls[1][1].body)).toEqual({version: 4, runtime: 'fixture-v1'})
  expect(request.mock.calls.at(-1)?.[0]).toBe('/api/v1/artifacts/output/content')
})

it('prevents retry after two failed recovery attempts', async () => {
  const exhausted = { ...run, status: 'timed_out', failure_code: 'deadline', retry_count: 2, can_retry: false }
  mount(vi.fn().mockResolvedValue(Response.json([exhausted])))
  await screen.findByText(/Retry limit reached/)
  expect(screen.getByRole('button', {name: 'Retry simulation'}).matches(':disabled')).toBe(true)
})

it('keeps starts unavailable during unconfirmed container cleanup', async () => {
  mount(vi.fn().mockResolvedValue(Response.json([{ ...run, status: 'stopping' }])))
  await screen.findByText(/waiting for Docker confirmation/)
  expect(screen.queryByRole('button')).toBeNull()
})

it('shows opted-in offline runs and labels unknown consumption without inventing totals', async () => {
  const stopped = { ...run, runtime: 'codex-offline-v1', status: 'cancelled',
    usage: { synthetic: true, state: 'unknown', reserved: 160 } }
  mount(vi.fn().mockResolvedValue(Response.json([stopped])), 320)
  await screen.findByText(/Synthetic usage · unknown · No charge/)
  screen.getByText('160 tokens reserved')
  screen.getByRole('button', { name: 'Run offline Codex' })
  expect(screen.queryByText(/cached/)).toBeNull()
})
