import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import Projects from './Projects'

const alex = { id: '1', name: 'Alex', role: 'Engineer', status: 'active' }
const lee = { id: '2', name: 'Lee', role: 'Designer', status: 'archived' }
const project = { id: 'p', version: 2, name: 'Sandbox', objective: 'Test', members: [lee] }

function mount(existing = false) {
  const request = vi.fn((path: string, options: RequestInit) => {
    if (options.method) return Promise.resolve(new Response(null, { status: 409 }))
    return Promise.resolve(Response.json(
      path.endsWith('employees') ? [alex, lee] : existing ? [project] : [],
      { headers: { 'X-AISC-CSRF': 'test' } },
    ))
  })
  vi.stubGlobal('fetch', request)
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>
    <Projects />
  </QueryClientProvider></MemoryRouter>)
  return request
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('offers active employees and preserves the draft on a rejected assignment', async () => {
  const request = mount()
  await screen.findByText('No projects yet')
  fireEvent.click(screen.getByText('New project'))
  fireEvent.click(await screen.findByRole('checkbox', { name: /Alex/ }))
  expect(screen.queryByText('Lee')).toBeNull()
  fireEvent.change(screen.getByLabelText('Project name'), { target: { value: 'Sandbox' } })
  fireEvent.change(screen.getByLabelText('Objective'), { target: { value: 'Test' } })
  fireEvent.click(screen.getByText('Create project'))
  await screen.findByRole('alert')
  screen.getByDisplayValue('Sandbox')
  const [, options] = request.mock.calls.find(([, init]) => init.method === 'POST')!
  expect(JSON.parse(String(options.body))).toEqual({
    name: 'Sandbox', objective: 'Test', employee_ids: ['1'],
  })
})

it('shows unavailable members and can replace them with active employees', async () => {
  const request = mount(true)
  await screen.findByText(/Unavailable \(archived\)/)
  fireEvent.click(screen.getByText('Edit'))
  fireEvent.click(await screen.findByRole('checkbox', { name: /Lee/ }))
  fireEvent.click(screen.getByRole('checkbox', { name: /Alex/ }))
  fireEvent.click(screen.getByText('Save changes'))
  await screen.findByRole('alert')
  const [path, options] = request.mock.calls.find(([, init]) => init.method === 'PUT')!
  expect(path).toBe('/api/v1/projects/p')
  expect(JSON.parse(String(options.body))).toMatchObject({ version: 2, employee_ids: ['1'] })
})
