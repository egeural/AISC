import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Play } from 'lucide-react'
import { history, simulate, type Execution } from '../services/executions'
import type { Task } from '../services/tasks'

function active(run?: Execution) {
  return run?.status === 'queued' || run?.status === 'running'
}

function Timeline({ run }: { run: Execution }) {
  return <div className="mt-3 text-sm">
    <p>{run.employee_name} · Profile v{run.employee_version} · {run.runtime}</p>
    <p className="text-xs mt-1">Execution {run.id}</p>
    <ol className="grid gap-2 mt-4" aria-live="polite">
      {run.events.map(event => <li key={event.sequence} className="flex flex-wrap gap-x-3">
        <time dateTime={event.created_at} className="text-slate-500 tabular-nums">
          {new Date(event.created_at).toLocaleTimeString()}
        </time>
        <span title={event.kind}>{event.message}</span>
      </li>)}
    </ol>
    {run.status === 'queued' && <p className="mt-3">Waiting for the local worker. If this persists, check that the worker is running.</p>}
  </div>
}

export default function Simulation({ task, token }: { task: Task, token: string }) {
  const client = useQueryClient()
  const queryKey = ['executions', task.id]
  const runs = useQuery({
    queryKey, queryFn: () => history(task.id), retry: false,
    refetchInterval: query => active(query.state.data?.[0]) ? 1000 : false,
  })
  const start = useMutation({
    mutationFn: () => simulate(task, token),
    onSuccess: run => {
      client.setQueryData<Execution[]>(queryKey, old =>
        [run, ...(old ?? []).filter(previous => previous.id !== run.id)])
    },
    onSettled: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: ['tasks'] }),
      ])
    },
  })
  const latest = runs.data?.[0]
  if (task.status === 'cancelled' && !latest && !runs.isError) return null
  return <section className="mt-5 border-t border-slate-200 pt-4">
    <div className="flex items-center flex-wrap justify-between gap-3">
      <h3 className="simulation-title">Simulation history</h3>
      {task.status === 'pending' && !active(latest) &&
        <button className="primary" disabled={!task.eligible || !runs.data || runs.isError || start.isPending}
          onClick={() => start.mutate()}>
          <Play size={15} />{start.isPending ? 'Requesting…' : latest ? 'Run again' : 'Run simulation'}
        </button>}
    </div>
    {runs.isError && <div role="alert">History unavailable. <button onClick={() => void runs.refetch()}>Retry</button></div>}
    {start.error && <p role="alert">{start.error.message}</p>}
    {latest && <div className="mt-4 rounded-xl bg-slate-50 p-4">
      <div className="flex flex-wrap items-center gap-3 text-sm font-medium">
        Attempt {latest.attempt}
        <span className="badge" data-state={latest.status}>{latest.status}</span>
        <time className="text-xs text-slate-600">{new Date(latest.created_at).toLocaleString()}</time>
      </div>
      <Timeline run={latest} />
    </div>}
    {runs.data?.slice(1).map(run => <details className="mt-3 text-sm" key={run.id}>
      <summary className="cursor-pointer">Attempt {run.attempt} · {run.status} · {new Date(run.created_at).toLocaleString()}</summary>
      <Timeline run={run} />
    </details>)}
  </section>
}
