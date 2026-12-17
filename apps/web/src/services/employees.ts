export type Profile = {
  name: string
  role: string
  instructions: string
  personality: string
  local_enabled?: boolean
  offline_token_limit?: number
}

export type Employee = Profile & {
  id: string
  version: number
  status: 'active' | 'disabled' | 'archived'
  created_at: string
  updated_at: string
}

const path = '/api/v1/employees'

export async function directory() {
  const response = await fetch(path, { cache: 'no-store', signal: AbortSignal.timeout(8000) })
  const token = response.headers.get('X-AISC-CSRF')
  if (!response.ok || !token) throw new Error('Could not load employees.')
  const employees: Employee[] = await response.json()
  return { employees, token }
}

export async function saveEmployee(
  token: string,
  changes: Profile | Pick<Employee, 'status'>,
  employee?: Employee,
): Promise<Employee> {
  let response: Response
  try {
    response = await fetch(employee ? path + '/' + employee.id : path, {
      method: employee ? 'PATCH' : 'POST',
      headers: { 'Content-Type': 'application/json', 'X-AISC-CSRF': token },
      body: JSON.stringify(employee ? { ...changes, version: employee.version } : changes),
      signal: AbortSignal.timeout(10000),
    })
  } catch {
    throw new Error('Save unconfirmed. Check the directory before retrying.')
  }
  if (response.status === 422) throw new Error('Check the required fields and text lengths.')
  if ([403, 404, 409].includes(response.status)) {
    throw new Error('The session or profile changed. Reload the page before editing.')
  }
  if (!response.ok) throw new Error('Save unconfirmed. Check the directory before retrying.')
  return response.json()
}
