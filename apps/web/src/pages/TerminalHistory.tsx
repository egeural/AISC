import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Terminal } from 'lucide-react'
import type { Task } from '../services/tasks'
import { write } from '../services/workspace'

const labels = {
  waiting: 'Waiting for SEND', approved: 'Prompt approved', cancelled: 'Cancelled',
  blocked: 'Blocked', expired: 'Expired', revise: 'Changes requested', completed: 'Completed',
}
type Handoff = {
  id: string, task_version: number, employee: string, provider: string,
  created_at: string, status: keyof typeof labels, note: string | null
}

export default function TerminalHistory({task, token, paused}: {task: Task, token: string, paused: boolean}) {
  const client = useQueryClient()
  const [selected, select] = useState('')
  const path = 'tasks/' + task.id + '/terminal'
  const history = useQuery({
    queryKey: ['terminal', task.id], retry: false,
    queryFn: async (): Promise<Handoff[]> => {
      const response = await fetch('/api/v1/' + path, {cache: 'no-store', signal: AbortSignal.timeout(6000)})
      if (!response.ok) throw Error('Terminal history unavailable.')
      return response.json()
    },
    refetchInterval: query => query.state.data?.some(row => row.status === 'waiting') ? 1500 : false,
  })
  const review = useMutation({
    mutationFn: ({id, body}: {id: string, body: object}) => write(path + '/' + id + '/review', token, body),
    onSettled: () => Promise.all([['tasks'], ['workspace'], ['terminal', task.id], ['activity', task.project_id]]
      .map(queryKey => client.invalidateQueries({queryKey}))),
  })
  if (history.isError) return <p role="alert">Terminal history unavailable. <button onClick={() => void history.refetch()}>Retry</button></p>
  if (!history.data?.length) return null
  const rows = history.data
  const available = rows.filter(row => row.status === 'approved' && task.status === 'pending' && row.task_version === task.version)
  const current = available.find(row => row.id === selected) ?? available[0]
  return <section className="mt-5 border-t border-slate-200 pt-4 text-sm">
    <h3 className="simulation-title flex gap-2 items-center"><Terminal size={16}/> Terminal history</h3>
    <ol className="mt-3 grid gap-2 max-h-56 overflow-auto" aria-live="polite">
      {rows.map(row => <li key={row.id} className="rounded-lg bg-slate-50 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <strong>{row.provider}</strong> · {row.employee} · {new Date(row.created_at).toLocaleString()}
          <span className="badge" data-state={row.status}>{labels[row.status]}</span>
          {row.status === 'approved' && !available.includes(row) && <span>Earlier task version</span>}
        </div>
        {row.note && <p className="whitespace-pre-wrap mt-2">{row.note}</p>}
      </li>)}
    </ol>
    {current && <form className="review mt-4" key={current.id} onSubmit={event => {
      event.preventDefault()
      const form = new FormData(event.currentTarget)
      const decision = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement)?.value
      if (decision) review.mutate({id: current.id, body: {
        decision, note: form.get('note'), checks: form.getAll('check').map(Number),
      }})
    }}>
      <h3>Review Terminal work</h3>
      <p className="mt-2">Bu etkileşimli Terminal oturumunun yanıtı AISC’ye kaydedilmedi. Yanıtı burada görmek için yukarıdaki “AISC’de incele” seçeneğiyle yeni bir inceleme başlat. Yeni gönderim tekrar kota kullanabilir.</p>
      <fieldset className="grid gap-3 mt-4" disabled={paused || !task.eligible || review.isPending}>
        {available.length > 1 && <label>Session to review
          <select value={current.id} onChange={event => { select(event.target.value); review.reset() }}>
            {available.map(row => <option key={row.id} value={row.id}>{row.provider} · {new Date(row.created_at).toLocaleString()}</option>)}
          </select>
        </label>}
        <strong>I verified in {current.provider}</strong>
        {task.acceptance_criteria.map((criterion, index) => <label key={index} className="team-choice">
          <input type="checkbox" name="check" value={index}/>{criterion}
        </label>)}
        <label>Result or revision notes
          <textarea name="note" rows={3} required maxLength={2000} placeholder="Summarize changes and tests or what remains. No secrets or transcripts."/>
        </label>
        <div className="flex flex-wrap gap-2">
          <button value="completed" className="primary">Approve and complete</button>
          <button value="revise">Request changes</button>
        </div>
        <p>Notes stay in AISC. Requesting changes keeps the task pending for another manual attempt.</p>
        {review.error && <p role="alert">{review.error.message}</p>}
      </fieldset>
    </form>}
  </section>
}
