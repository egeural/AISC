export type Assignment = {
  source?: string
  depends_on?: string | null
  employee_id: string
  title: string
  description: string
  acceptance_criteria: string[]
}

export type Task = Assignment & {
  id: string
  version: number
  project_id: string
  project_name: string
  employee_name: string
  local_enabled?: boolean
  has_source?: boolean
  has_terminal?: boolean
  latest_attempt?: string | null
  eligible: boolean
  offline_token_limit?: number
  status: 'draft' | 'pending' | 'cancelling' | 'cancelled' | 'completed' | 'planned'
}

export type TaskChange =
  | { action: 'create', fields: Assignment, project: string, status: 'draft' | 'pending' }
  | { action: 'edit', fields: Assignment, task: Task }
  | { action: 'submit' | 'cancel', task: Task }

const path = '/api/v1/tasks'

export async function listTasks() {
  const response = await fetch(path, { cache: 'no-store', signal: AbortSignal.timeout(8000) })
  const token = response.headers.get('X-AISC-CSRF')
  if (!response.ok || !token) throw new Error('Tasks unavailable.')
  const tasks: Task[] = await response.json()
  return { tasks, token }
}

export async function changeTask(token: string, change: TaskChange): Promise<Task> {
  const url = change.action === 'create' ? path
    : path + '/' + change.task.id + (change.action === 'edit' ? '' : '/' + change.action)
  const body = change.action === 'create'
    ? { ...change.fields, project_id: change.project, status: change.status }
    : { ...(change.action === 'edit' ? change.fields : {}), version: change.task.version }
  const response = await fetch(url, {
    method: change.action === 'edit' ? 'PUT' : 'POST',
    headers: { 'Content-Type': 'application/json', 'X-AISC-CSRF': token },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(10000),
  }).catch(() => null)
  if (response?.status === 422) throw new Error('Check the required fields and acceptance criteria.')
  if (response?.status === 409) {
    const error = await response.json()
    throw new Error(error.detail)
  }
  if (response?.status === 403) throw new Error('Refresh the dashboard before saving.')
  if (!response?.ok) throw new Error('Save unconfirmed. Check the task list before retrying.')
  return response.json()
}
