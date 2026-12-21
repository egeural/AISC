import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { readSource, type Execution } from '../services/executions'
import { write } from '../services/workspace'
import type { Task } from '../services/tasks'
import type { Project } from '../services/projects'

export default function Review({run, task, token, project}: {
  run: Execution, task: Task, token: string, project?: Project
}) {
  const client = useQueryClient()
  const file = run.artifact!
  const inspection=run.runtime.startsWith('inspect-')
  const plan = run.runtime === 'local-plan'
  const batch=run.runtime==='local-project'
  const source = useQuery({queryKey:[batch?'patch':'source',file.id], queryFn:async()=>{
    if(!batch)return readSource(file.id)
    const response=await fetch('/api/v1/executions/'+run.id+'/patch',{cache:'no-store'})
    if(!response.ok)throw Error('Patch unavailable')
    return response.text()
  },retry:false})
  const steps: string[] = plan && source.data ? JSON.parse(source.data) : []
  const review = useMutation({
    mutationFn: (body:object) => write('executions/'+run.id+'/review',token,body),
    onSettled: () => Promise.all([['tasks'],['workspace'],['files',task.project_id],['executions',task.id]].map(queryKey=>client.invalidateQueries({queryKey}))),
  })
  return <form className="review mt-5" onSubmit={e=>{
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    const decision = ((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement).value
    review.mutate({decision,note:data.get('note'),checks:data.getAll('check').map(Number),
      assignments:decision==='accept' ? data.getAll('assignee') : []})
  }}>
    <h3 className="mt-0">{inspection ? 'İncelemeyi değerlendir' : plan ? 'Review and delegate' : batch ? 'Review project patch' : 'Review component'}</h3>
    <p className="my-3 text-sm">{inspection ? 'Yanıtı kontrol et. Onay görevi kapatır, dosyaları değiştirmez.' : plan ? 'Approval creates linked tasks. Review each result before starting the next step.' :
      batch ? 'Approval updates the stored project copy only. Check the diff and run your own tests before confirming.' :
      'Inspect the source and confirm the requirements. Static checks cannot verify behavior.'}</p>
    {source.isError && <p role="alert">Source unavailable.</p>}
    {source.data && !plan && !inspection && <pre className="overflow-auto max-h-80 bg-slate-950 text-white p-4 rounded-lg text-xs">{source.data}</pre>}
    <fieldset className="grid gap-3 mt-4 text-sm" disabled={!source.data || review.isPending}>
      {steps.map((step,index)=><label key={index}>{index+1}. {step}
        <select name="assignee" defaultValue={task.employee_id}>
          {project?.members.filter(m=>m.status==='active').map(m=><option key={m.id} value={m.id}>{m.name} · {m.role}</option>)}
        </select></label>)}
      <b>{plan ? 'This plan covers' : 'I verified'}</b>
      {task.acceptance_criteria.map((criterion,index)=><label key={index} className="team-choice">
        <input type="checkbox" name="check" value={index}/>{criterion}
      </label>)}
      <label>Review notes<textarea name="note" rows={2} maxLength={600} placeholder={inspection?"Değişiklik istiyorsan geri bildirim yaz. Yeni gönderim için tekrar onay gerekir.":"Required for a revision. The next local attempt receives your feedback."}/></label>
      <div className="flex flex-wrap gap-2">
        <button value="accept" className="primary">{plan ? 'Approve and create tasks' : 'Approve and complete'}</button>
        <button value="revise">Request changes</button>
      </div>
      {review.error && <p role="alert">{review.error.message}</p>}
    </fieldset>
  </form>
}
