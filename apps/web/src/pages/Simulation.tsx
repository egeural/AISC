import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Box, Play } from 'lucide-react'
import { history, simulate, readSource, type Artifact, type Execution, type Runtime } from '../services/executions'
import type { Task } from '../services/tasks'

function active(run?: Execution) {
  return run?.status === 'queued' || run?.status === 'running'
}

function SourceViewer({ file }: { file: Artifact }) {
  const [open, setOpen] = useState(false)
  const source = useQuery({
    queryKey: ['source', file.id], queryFn: () => readSource(file.id), enabled: open, retry: false,
  })
  return <div className="mt-4 min-w-0 rounded-lg border border-slate-200 bg-white p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <span className="font-medium">{file.filename} · {file.size_bytes} bytes</span>
      <button aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Hide source' : 'View source'}
      </button>
    </div>
    {open && <>
      <p className="my-3 text-xs">SHA-256 · {file.sha256}</p>
      {source.isPending && <p>Loading source…</p>}
      {source.isError && <div role="alert">Source unavailable.{' '}
        <button onClick={() => void source.refetch()}>Retry</button>
      </div>}
      {source.isSuccess && <pre className="max-h-96 overflow-auto rounded-lg bg-slate-950 p-4 text-xs leading-5 text-slate-100"
        tabIndex={0} aria-label={file.filename}>{source.data}</pre>}
    </>}
  </div>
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
    {run.artifact && <SourceViewer file={run.artifact} />}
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
    mutationFn: (runtime: Runtime) => simulate(task, token, runtime),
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
      <h3 className="simulation-title">Execution history</h3>
      {task.status === 'pending' && !active(latest) &&
        <fieldset className="flex flex-wrap gap-2" disabled={!task.eligible || !runs.data || runs.isError || start.isPending}>
          <button onClick={() => start.mutate('fake-v1')}>
            <Play size={15} />{latest?.runtime === 'fake-v1' ? 'Run again' : 'Run simulation'}
          </button>
          <button className="primary" onClick={() => start.mutate('fixture-v1')}>
            <Box size={16} />Run isolated fixture
          </button>
        </fieldset>}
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
