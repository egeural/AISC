import Inspection, { InspectionReport } from './Inspection'
import { FileTask, type Selection } from './ProjectFiles'
import Review from './Review'
import type { Project } from '../services/projects'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Box, Play } from 'lucide-react'
import { cancelAttempt, history, simulate, readSource, type Artifact, type Execution, type Runtime } from '../services/executions'
import type { Task } from '../services/tasks'

function active(run?: Execution) {
  return run?.status === 'stopping' || run?.status === 'queued' || run?.status === 'running'
}

function SourceViewer({ file }: { file: Artifact }) {
  const [open, setOpen] = useState(false)
  const source = useQuery({
    queryKey: ['source', file.id], queryFn: () => readSource(file.id), enabled: open, retry: false,
  })
  return <div className="mt-4 min-w-0 rounded-lg border border-slate-200 bg-white p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <span className="font-medium">{file.filename} · {file.size_bytes} bytes</span>
        <a href={'/api/v1/artifacts/'+file.id+'/content'} download={file.filename}>Download</a>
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
    {run.runtime.startsWith('inspect-') && <div className="mb-3 rounded-lg bg-indigo-50 p-3 font-medium text-indigo-900" role="status">
      {run.runtime==='inspect-claude'?'Claude Code':'Codex'} · {run.status==='running'?'İnceleme sürüyor':run.status==='succeeded'?'Yanıt hazır':run.status}
      <p className="mt-1 text-xs">Salt okunur · Dosyalar yaklaşık 2 saniyede bir kontrol edilir.</p>
    </div>}
    <p>{run.employee_name} · Profile v{run.employee_version} · {run.runtime}</p>
    <p className="text-xs mt-1">Execution {run.id}</p>
    {run.usage && <div className="mt-3 rounded-lg border border-slate-200 bg-white p-3">
      <p className="font-medium">Synthetic usage · {run.usage.state} · No charge</p>
      {run.usage.state === 'recorded'
        ? <p>{run.usage.input_tokens} input ({run.usage.cached_input_tokens} cached) · {run.usage.output_tokens} output</p>
        : <p>{run.usage.reserved} tokens {run.usage.state === 'released' ? 'released' : 'reserved'}</p>}
    </div>}
    <ol className="grid gap-2 mt-4" aria-live="polite">
      {run.events.map(event => <li key={event.sequence} className="flex flex-wrap gap-x-3">
        <time dateTime={event.created_at} className="text-slate-500 tabular-nums">
          {new Date(event.created_at).toLocaleTimeString()}
        </time>
        <span title={event.kind}>{event.message}</span>
      </li>)}
    </ol>
    {run.status === 'stopping' && <p>{run.runtime.startsWith('inspect-')?'CLI durduruluyor…':'Stopping · waiting for Docker confirmation'}</p>}
    {run.status === 'running' && run.deadline_at && <p>
      Deadline {new Date(run.deadline_at).toLocaleTimeString()}
      {run.heartbeat_at && ' · Heartbeat ' + new Date(run.heartbeat_at).toLocaleTimeString()}
    </p>}
    {run.review && <p className="my-3">Review · {run.review.decision === 'accept' ? 'Accepted' : 'Changes requested'} · {new Date(run.review.at).toLocaleString()} {run.review.note}</p>}
    {run.started_at && run.finished_at && <p className="mt-2 text-xs">Duration · {Math.max(0,(Date.parse(run.finished_at)-Date.parse(run.started_at))/1000).toFixed(1)}s</p>}
    {run.failure_code && <p className="mt-2">Reason · {run.failure_code.replaceAll('_', ' ')}</p>}
    {run.retry_count > 0 && <p>Manual retry {run.retry_count} of 2</p>}
    {['local-coder','local-project'].includes(run.runtime) && run.artifact && <a className="mt-3" download={run.runtime==='local-project'?'changes.patch':'Component.patch'}
      href={'/api/v1/executions/'+run.id+'/patch'}>Download patch against starting source</a>}
    {run.artifact && (run.runtime.startsWith('inspect-')
      ? <InspectionReport file={run.artifact}/> : <SourceViewer file={run.artifact} />)}
    {run.status === 'queued' && <p className="mt-3">Waiting for the local worker. If this persists, check that the worker is running.</p>}
  </div>
}

export default function Simulation({ task, token, paused, project, blocked }: { task: Task, token: string, paused?: boolean, project?: Project, blocked?:boolean }) {
  const client = useQueryClient()
  const queryKey = ['executions', task.id]
  const runs = useQuery({
    queryKey, queryFn: () => history(task.id), retry: false,
    refetchInterval: query => active(query.state.data?.[0]) ? 1000 : false,
  })
  const start = useMutation({
    mutationFn: (runtime: Runtime | Selection) => typeof runtime==='string' ? simulate(task, token, runtime) : simulate(task,token,'local-project',runtime),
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
  const cancel = useMutation({
    mutationFn: (id: string) => cancelAttempt(id, token),
    onSettled: () => client.invalidateQueries({ queryKey }),
  })
  const latest = runs.data?.[0]
  function previousFailure(runtime: Runtime) {
    const last = runs.data?.find(run => run.runtime === runtime)
    return last && ['failed', 'timed_out', 'interrupted'].includes(last.status) ? last : undefined
  }
  const batch = previousFailure('local-project')
  const coder = previousFailure('local-coder')
  const planner = previousFailure('local-plan')
  const awaiting = task.status==='pending' && latest?.status==='succeeded' && (latest.runtime.startsWith('local-') || latest.runtime.startsWith('inspect-')) && !latest.review && latest.artifact
  const fake = previousFailure('fake-v1')
  const offline = previousFailure('codex-offline-v1')
  const fixture = previousFailure('fixture-v1')
  if (task.status === 'cancelled' && !latest && !runs.isError) return null
  return <section className="mt-5 border-t border-slate-200 pt-4">
    {task.status==='pending' && !active(latest) && !awaiting && !blocked &&
      <Inspection key={task.version} task={task} token={token}
        disabled={!!(paused || !task.eligible || !runs.data || runs.isError || start.isPending)}/>}
    <div className="mt-4 flex items-center flex-wrap justify-between gap-3">
      <h3 className="simulation-title">Execution history</h3>
      {task.status === 'pending' && !active(latest) && !awaiting && !blocked &&
        <fieldset className="flex flex-wrap gap-2" disabled={paused || !task.eligible || !runs.data || runs.isError || start.isPending}>
          {task.local_enabled && <>
            <button className="primary" disabled={coder && !coder.can_retry} onClick={()=>start.mutate('local-coder')}>
              <Play size={15}/>{coder ? 'Retry local AI' : 'Build with local AI'}
            </button>
            {!task.depends_on && <button disabled={planner && !planner.can_retry} onClick={()=>start.mutate('local-plan')}>
              {planner ? 'Retry plan' : 'Plan and delegate'}
            </button>}
          </>}
          <button disabled={fake && !fake.can_retry} onClick={() => start.mutate('fake-v1')}>
            <Play size={15} />{fake ? 'Retry simulation' : latest?.runtime === 'fake-v1' ? 'Run again' : 'Run simulation'}
          </button>
          <button disabled={fixture && !fixture.can_retry} onClick={() => start.mutate('fixture-v1')}>
            <Box size={16} />{fixture ? 'Retry fixture' : 'Run isolated fixture'}
          </button>
          {!!task.offline_token_limit && <button disabled={offline && !offline.can_retry}
            onClick={() => start.mutate('codex-offline-v1')}>
            <Play size={15} />{offline ? 'Retry offline Codex' : 'Run offline Codex'}
          </button>}
        </fieldset>}
    </div>
    {task.status==='pending' && !active(latest) && !awaiting && !blocked && <FileTask token={token} task={task} project={project}
      disabled={!!(paused || !task.eligible || !runs.data || runs.isError || start.isPending)}
      retryBlocked={!!(batch && !batch.can_retry)}
      start={start.mutate}/>}
    {blocked && task.status==='pending' && <p className="mt-3">Waiting for predecessor approval.</p>}
    {task.local_enabled===false && <p>Local AI is disabled for this employee.</p>}
    {[fake, fixture, offline, coder, planner,batch].map(run => run && !run.can_retry && <p key={run.id} role="alert">
      {run.runtime} · {run.retry_count >= 2 ? 'Retry limit reached.' : 'Review required before retrying.'}
    </p>)}
    {latest && ['queued','running'].includes(latest.status) &&
      <button className="danger mt-3" disabled={cancel.isPending}
        onClick={() => cancel.mutate(latest.id)}>Stop attempt</button>}
    {cancel.error && <p role="alert">{cancel.error.message}</p>}
    {runs.isError && <div role="alert">History unavailable. <button onClick={() => void runs.refetch()}>Retry</button></div>}
    {start.error && <p role="alert">{start.error.message}</p>}
    {latest && <div className="mt-4 rounded-xl bg-slate-50 p-4">
      <div className="flex flex-wrap items-center gap-3 text-sm font-medium">
        Attempt {latest.attempt}
        <span className="badge" data-state={latest.status}>{latest.status}</span>
        <time className="text-xs text-slate-600">{new Date(latest.created_at).toLocaleString()}</time>
      </div>
      <Timeline run={latest} />
      {awaiting && <Review key={latest.id} task={task} project={project} token={token} run={latest}/> }
    </div>}
    {runs.data?.slice(1).map(run => <details className="mt-3 text-sm" key={run.id}>
      <summary className="cursor-pointer">Attempt {run.attempt} · {run.status} · {new Date(run.created_at).toLocaleString()}</summary>
      <Timeline run={run} />
    </details>)}
  </section>
}
