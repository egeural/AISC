import type { Task } from './tasks'

export type Execution = {
  id: string
  task_id: string
  attempt: number
  runtime: string
  employee_name: string
  employee_version: number
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
  created_at: string
  started_at: string | null
  finished_at: string | null
  events: { sequence: number, kind: string, message: string, created_at: string }[]
}

const path = (id: string) => '/api/v1/tasks/' + id + '/executions'

export async function history(id: string): Promise<Execution[]> {
  const response = await fetch(path(id), { cache: 'no-store', signal: AbortSignal.timeout(8000) })
  if (!response.ok) throw new Error('Simulation history unavailable.')
  return response.json()
}

export async function simulate(task: Task, token: string): Promise<Execution> {
  const response = await fetch(path(task.id), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-AISC-CSRF': token },
    body: JSON.stringify({ version: task.version }),
    signal: AbortSignal.timeout(8000),
  }).catch(() => null)
  if (response?.status === 409) throw new Error((await response.json()).detail)
  if (response?.status === 403) throw new Error('Refresh the page before starting a simulation.')
  if (!response?.ok) throw new Error('Request unconfirmed. Check simulation history before retrying.')
  return response.json()
}
