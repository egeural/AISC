import type { Task } from './tasks'

export type Runtime = 'fake-v1' | 'fixture-v1' | 'codex-offline-v1' | 'local-coder' | 'local-plan' | 'local-project'

export type Artifact = { id: string, filename: string, size_bytes: number, sha256: string }

export type Execution = {
  review?: { decision: string, note: string, at: string } | null
  usage?: {
    synthetic: true
    state: 'reserved' | 'authorized' | 'recorded' | 'unknown' | 'released'
    reserved: number
    input_tokens: number | null
    cached_input_tokens: number | null
    output_tokens: number | null
  } | null
  artifact?: Artifact | null
  id: string
  task_id: string
  attempt: number
  runtime: string
  employee_name: string
  employee_version: number
  heartbeat_at: string | null
  deadline_at: string | null
  failure_code: string | null
  retry_count: number
  can_retry: boolean
  status: 'stopping' | 'timed_out' | 'interrupted' | 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
  created_at: string
  started_at: string | null
  finished_at: string | null
  events: { sequence: number, kind: string, message: string, created_at: string }[]
}

const path = (id: string) => '/api/v1/tasks/' + id + '/executions'

export async function history(id: string): Promise<Execution[]> {
  const response = await fetch(path(id), { cache: 'no-store', signal: AbortSignal.timeout(8000) })
  if (!response.ok) throw new Error('Execution history unavailable.')
  return response.json()
}

export async function simulate(task: Task, token: string, runtime: Runtime, selection?: {targets:string[],revision:number}): Promise<Execution> {
  const response = await fetch(path(task.id), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-AISC-CSRF': token },
    body: JSON.stringify({ version: task.version, runtime, ...selection }),
    signal: AbortSignal.timeout(8000),
  }).catch(() => null)
  if (response?.status === 409) throw new Error((await response.json()).detail)
  if (response?.status === 403) throw new Error('Refresh the page before starting a simulation.')
  if (!response?.ok) throw new Error('Request unconfirmed. Check execution history before retrying.')
  return response.json()
}

export async function readSource(id: string): Promise<string> {
  const response = await fetch('/api/v1/artifacts/' + id + '/content', {
    cache: 'no-store', signal: AbortSignal.timeout(8000),
  })
  if (!response.ok || !response.headers.get('Content-Type')?.startsWith('text/plain')) {
    throw new Error('Unable to load verified source.')
  }
  return response.text()
}

export type Control = {
  online: boolean
  paused: boolean
  stopping: number
  heartbeat_at: string | null
}

export async function readControl(): Promise<Control> {
  const response = await fetch('/api/v1/execution-control', {
    cache: 'no-store', signal: AbortSignal.timeout(5000),
  })
  if (!response.ok) throw new Error('Worker status unavailable.')
  return response.json()
}

async function command(url: string, token: string) {
  const response = await fetch(url, {
    method: 'POST', headers: { 'X-AISC-CSRF': token }, signal: AbortSignal.timeout(8000),
  })
  if (!response.ok) throw new Error('Control request unconfirmed. Refresh and check the current status.')
  return response.json()
}

export function switchQueue(action: 'stop' | 'resume', token: string): Promise<Control> {
  return command('/api/v1/execution-control/' + action, token)
}

export function cancelAttempt(id: string, token: string): Promise<Execution> {
  return command('/api/v1/executions/' + id + '/cancel', token)
}
