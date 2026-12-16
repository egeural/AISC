import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import Dashboard from './Dashboard'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function mount() {
  render(<QueryClientProvider client={new QueryClient()}>
    <Dashboard />
  </QueryClientProvider>)
}

it('distinguishes a database failure from an API failure and recovers', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(Response.json({status: 'ok', version: '0.1.0'}))
    .mockResolvedValueOnce(Response.json({database: 'unavailable'}, {status: 503}))
    .mockResolvedValueOnce(Response.json({status: 'ok', version: '0.1.0'}))
    .mockResolvedValueOnce(Response.json({database: 'connected'}))
  vi.stubGlobal('fetch', fetchMock)
  mount()
  screen.getByText('Checking services')
  await screen.findByText('Database unavailable')
  screen.getByText('Connected')
  screen.getByText('0.1.0')
  fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
  await screen.findByText('All systems operational')
  expect(screen.getAllByText('Connected')).toHaveLength(2)
})

it('does not infer database failure from a proxy outage', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')))
  mount()
  await screen.findByText('API unavailable')
  screen.getByText('Unknown')
})
