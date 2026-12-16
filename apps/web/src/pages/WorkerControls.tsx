import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type Control, switchQueue } from '../services/executions'

export default function WorkerControls({ state, token }: { state?: Control, token: string }) {
  const client = useQueryClient()
  const change = useMutation({
    mutationFn: (action: 'stop' | 'resume') => switchQueue(action, token),
    onSuccess: next => client.setQueryData(['control'], next),
    onSettled: async () => {
      await Promise.all(['control', 'tasks', 'executions'].map(key =>
        client.invalidateQueries({queryKey: [key]})))
    },
  })
  return <section className="panel mb-5">
    <div className="flex flex-wrap justify-between items-center gap-3">
      <div role="status">
        <h2>{state?.paused ? 'Emergency stop active' : 'Execution worker'}</h2>
        <p className="text-sm">{!state ? 'Checking worker status…' : state.online ? 'Online' : 'No recent heartbeat'}
          {state?.heartbeat_at && ' · Last seen ' + new Date(state.heartbeat_at).toLocaleTimeString()}
        </p>
        {!!state?.stopping && <p>Waiting for confirmed container removal.</p>}
      </div>
      {state?.paused
        ? <button disabled={change.isPending || !!state.stopping} onClick={() => change.mutate('resume')}>Resume queue</button>
        : <button className="danger" disabled={change.isPending} onClick={() => change.mutate('stop')}>Emergency stop</button>}
    </div>
    <p className="mt-3 text-sm">{state?.paused ? 'Resuming permits new runs. Stopped attempts stay in history.'
      : 'Emergency stop cancels all queued and running attempts across all projects and blocks new starts.'}</p>
    {change.isError && <p role="alert">Request unconfirmed. Refresh to verify the queue.</p>}
  </section>
}
