import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import Tasks from './Tasks'

const alex = { id: 'a', name: 'Alex', status: 'active', role: 'UI' }
const lee = { id: 'b', name: 'Lee', status: 'disabled', role: 'QA' }
const projects = [
  { id: 'p', name: 'Sandbox', members: [alex, lee] },
  { id: 'q', name: 'Other', members: [] },
]

function mount(tasks: object[] = []) {
  const request = vi.fn((path: string, options: RequestInit) => {
    if (options.method) return Promise.resolve(Response.json({ detail: 'Team changed' }, { status: 409 }))
    return Promise.resolve(Response.json(path.endsWith('projects') ? projects : tasks,
      { headers: { 'X-AISC-CSRF': 'test' } }))
  })
  vi.stubGlobal('fetch', request)
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>
    <Tasks />
  </QueryClientProvider></MemoryRouter>)
  return request
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function change(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

it('clears the assignee when the project changes and excludes disabled members', async () => {
  mount()
  await screen.findByText('No tasks yet')
  fireEvent.click(screen.getByText('New task'))
  expect(screen.queryByText(/Lee/)).toBeNull()
  change('Assign to', 'a')
  change('Project', 'q')
  expect(screen.queryByText(/Alex/)).toBeNull()
  expect((screen.getByText('Save draft') as HTMLButtonElement).disabled).toBe(true)
})

it('sends individual checks and keeps the form after rejection', async () => {
  const request = mount()
  await screen.findByText('No tasks yet')
  fireEvent.click(screen.getByText('New task'))
  change('Assign to', 'a')
  change('Title', 'Summary')
  change('Description', 'Build component')
  change('Acceptance criteria', 'Distance\n\n Duration ')
  fireEvent.click(screen.getByText('Save draft'))
  await screen.findByText('Team changed')
  screen.getByDisplayValue('Summary')
  const [, options] = request.mock.calls.find(([, init]) => init.method === 'POST')!
  expect(JSON.parse(String(options.body))).toMatchObject({
    employee_id: 'a', project_id: 'p', status: 'draft',
    acceptance_criteria: ['Distance', 'Duration'],
  })
})

it('blocks submission when a draft loses its assignee and filters by project', async () => {
  mount([{ id: 't', project_id: 'p', status: 'draft', eligible: false,
    title: 'Summary', acceptance_criteria: ['Distance'] }])
  const submit = await screen.findByText('Submit task') as HTMLButtonElement
  expect(submit.disabled).toBe(true)
  change('Filter by project', 'q')
  screen.getByText('No tasks yet')
})

it('combines search, project and status filters and resets empty results', async () => {
  const draft = { project_id: 'p', project_name: 'Sandbox', status: 'draft', eligible: true, acceptance_criteria: ['Distance'] }
  mount([{ ...draft, id:'a', title:'Chart', employee_name:'Alex' },
    { ...draft, id:'b', title:'Counter', employee_name:'Sam' }])
  await screen.findByText('Chart')
  change('Search tasks', 'aleX')
  expect(screen.queryByText('Counter')).toBeNull()
  change('Filter by project', 'p')
  change('Filter by status', 'draft')
  screen.getByText('Chart')
  change('Filter by status', 'completed')
  screen.getByText('No matching tasks')
  fireEvent.click(screen.getByText('Show all tasks'))
  screen.getByText('Counter')
  screen.getByText('Chart')
})
