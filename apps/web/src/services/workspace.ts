import { useQuery } from '@tanstack/react-query'

export type Activity = {
  id: string, task: string, title: string, project: string, project_id: string,
  employee: string, status: string, at: string, runtime: string
}
type Summary = {
  token: string, employees: number, projects: number, pending: number, completed: number,
  failed: number, running: number, queued: number, reviews: number, synthetic: number,
  today: number, daily_limit: number, activity: Activity[]
}
export function useWorkspace() {
  return useQuery({
    queryKey: ['workspace'], refetchInterval: 4000, retry: false,
    queryFn: async (): Promise<Summary> => {
      const res = await fetch('/api/v1/workspace', {cache:'no-store', signal: AbortSignal.timeout(6000)})
      if (!res.ok) throw Error('Workspace unavailable')
      return {...await res.json(), token: res.headers.get('X-AISC-CSRF')}
    },
  })
}

export async function write(path: string, token: string, data: object, method = 'POST') {
  const res = await fetch('/api/v1/' + path, {
    method, headers: {'Content-Type':'application/json', 'X-AISC-CSRF':token},
    body: JSON.stringify(data), signal: AbortSignal.timeout(10000),
  })
  if (!res.ok) {
    const message = (await res.json()).detail
    throw Error(typeof message === 'string' ? message : 'Check your entries and try again.')
  }
}
