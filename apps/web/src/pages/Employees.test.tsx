import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import Employees from './Employees'

const alex = {
  id: '1', name: 'Alex', role: 'Frontend Engineer', personality: 'Precise',
  instructions: 'Use accessible labels.', version: 3, status: 'active',
}

function mount(status = 'active') {
  const request = vi.fn().mockResolvedValueOnce(
    Response.json([{ ...alex, status }], { headers: { 'X-AISC-CSRF': 'test' } }),
  )
  vi.stubGlobal('fetch', request)
  render(<QueryClientProvider client={new QueryClient()}>
    <Employees />
  </QueryClientProvider>)
  return request
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('sends versioned changes and preserves the draft on conflict', async () => {
  const request = mount()
  request.mockResolvedValueOnce(new Response(null, {status: 409}))
  fireEvent.click(await screen.findByText('Alex'))
  const role = screen.getByLabelText('Role') as HTMLInputElement
  fireEvent.change(role, { target: { value: 'UX engineer' } })
  fireEvent.click(screen.getByText('Save changes'))
  await screen.findByRole('alert')
  expect(role.value).toBe('UX engineer')
  const [path, options] = request.mock.calls[1]
  expect(path).toBe('/api/v1/employees/1')
  expect(options.method).toBe('PATCH')
  expect(options.headers['X-AISC-CSRF']).toBe('test')
  expect(JSON.parse(options.body)).toMatchObject({ version: 3, role: 'UX engineer' })
})

it('does not archive without confirmation', async () => {
  const request = mount()
  fireEvent.click(await screen.findByText('Alex'))
  fireEvent.click(screen.getByText('Archive'))
  fireEvent.click(screen.getByText('Keep employee'))
  expect(request).toHaveBeenCalledTimes(1)
})

it('keeps archived records out of the directory and read-only', async () => {
  mount('archived')
  await screen.findByText('No employees yet')
  fireEvent.click(screen.getByText('Archived'))
  fireEvent.click(screen.getByText('Alex'))
  expect(screen.getByLabelText('Name').hasAttribute('readonly')).toBe(true)
  expect(screen.queryByText('Save changes')).toBeNull()
})
