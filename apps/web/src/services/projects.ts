import type { Employee } from './employees'

export type Project = {
  id: string
  version: number
  name: string
  objective: string
  members: Pick<Employee, 'id' | 'name' | 'role' | 'status'>[]
}

export type ProjectDraft = Pick<Project, 'name' | 'objective'> & { employee_ids: string[] }

const path = '/api/v1/projects'

export async function listProjects() {
  const response = await fetch(path, { cache: 'no-store', signal: AbortSignal.timeout(8000) })
  const token = response.headers.get('X-AISC-CSRF')
  if (!response.ok || !token) throw new Error('Projects unavailable.')
  const projects: Project[] = await response.json()
  return { projects, token }
}

export async function saveProject(token: string, draft: ProjectDraft, project?: Project): Promise<Project> {
  const response = await fetch(project ? path + '/' + project.id : path, {
    method: project ? 'PUT' : 'POST',
    headers: { 'Content-Type': 'application/json', 'X-AISC-CSRF': token },
    body: JSON.stringify(project ? { ...draft, version: project.version } : draft),
    signal: AbortSignal.timeout(10000),
  }).catch(() => null)
  if (response?.status === 422) throw new Error('Enter a project name and objective.')
  if (response && [403, 404, 409].includes(response.status)) {
    throw new Error('The project, employee availability or session changed. Reload before saving.')
  }
  if (!response?.ok) throw new Error('Save unconfirmed. Check the project list before retrying.')
  return response.json()
}
