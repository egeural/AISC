import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import WorkerControls from './WorkerControls'
import { readControl } from '../services/executions'
import Simulation from './Simulation'
import { ListChecks, Plus } from 'lucide-react'
import { listProjects, type Project } from '../services/projects'
import { changeTask, listTasks, type Task, type TaskChange } from '../services/tasks'

type EditorProps = {
  draft?: Task
  projects: Project[]
  initialProject: string
  save: (change: TaskChange) => void
  close: () => void
  busy: boolean
}

function Editor({ draft, projects, initialProject, save, close, busy }: EditorProps) {
  const [projectId, choose] = useState(draft?.project_id || initialProject || projects[0]?.id)
  const [error, setError] = useState('')
  const project = projects.find(row => row.id === projectId)
  const members = project?.members.filter(member => member.status === 'active') ?? []

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const field = (name: string) => String(form.get(name) ?? '').trim()
    const criteria = field('criteria').split('\n').map(line => line.trim()).filter(Boolean)
    if (!criteria.length || criteria.length > 30 || criteria.some(line => line.length > 500)) {
      setError('Add 1–30 checks, each up to 500 characters.')
      return
    }
    const fields = {
      title: field('title'), description: field('description'),
      acceptance_criteria: criteria, employee_id: field('employee'),
    }
    if (!fields.title || !fields.description || !members.some(m => m.id === fields.employee_id)) {
      setError('Enter a title, description and active team member.')
      return
    }
    setError('')
    if (draft) save({ action: 'edit', task: draft, fields })
    else {
      const button = (event.nativeEvent as SubmitEvent).submitter
      save({ action: 'create', fields, project: projectId,
        status: button?.getAttribute('value') === 'pending' ? 'pending' : 'draft' })
    }
  }

  return <form className="panel editor" onSubmit={submit}>
    <fieldset disabled={busy} className="grid min-w-0 gap-5">
      <h2>{draft ? 'Edit draft' : 'New task'}</h2>
      <div className="grid gap-4 sm:grid-cols-2">
        <label>Project
          <select disabled={!!draft} value={projectId} onChange={e => choose(e.target.value)}>
            {projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <label>Assign to
          <select key={projectId} name="employee" required defaultValue={draft?.employee_id ?? ''}>
            <option value="">Choose an employee</option>
            {members.map(m => <option key={m.id} value={m.id}>{m.name} · {m.role}</option>)}
          </select>
        </label>
      </div>
      {!members.length && <p>No active team members. <Link to="/projects">Update the project team →</Link></p>}
      <label>Title<input required name="title" maxLength={160} defaultValue={draft?.title}
        placeholder="Build a workout summary" /></label>
      <label>Description<textarea required name="description" rows={3} maxLength={8000}
        defaultValue={draft?.description} placeholder="Describe the deliverable." /></label>
      <label>Acceptance criteria<textarea required name="criteria" rows={4}
        defaultValue={draft?.acceptance_criteria.join('\n')} aria-describedby="criteria-help"
        placeholder="Display distance in kilometers." /></label>
      <p id="criteria-help">One check per line. Up to 30 checks of 500 characters each.</p>
      {error && <p role="alert">{error}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={close}>Discard</button>
        <button disabled={!members.length} value="draft">{draft ? 'Save changes' : 'Save draft'}</button>
        {!draft && <button disabled={!members.length} className="primary" value="pending">Submit task</button>}
      </div>
    </fieldset>
  </form>
}

export default function Tasks() {
  const client = useQueryClient()
  const [params, setParams] = useSearchParams()
  const filter = params.get('project') ?? ''
  const [editing, edit] = useState<Task | 'new' | null>(null)
  const [confirm, ask] = useState('')
  const projects = useQuery({ queryKey: ['projects'], queryFn: listProjects, retry: false })
  const control = useQuery({ queryKey: ['control'], queryFn: readControl, retry: false, refetchInterval: 2500 })
  const tasks = useQuery({
    queryKey: ['tasks'], queryFn: listTasks, retry: false,
    refetchInterval: query => query.state.data?.tasks.some(t => t.status === 'cancelling') ? 1000 : false,
  })
  const save = useMutation({
    mutationFn: (change: TaskChange) => changeTask(tasks.data!.token, change),
    onSuccess(saved, change) {
      client.setQueryData<Awaited<ReturnType<typeof listTasks>>>(['tasks'], old =>
        old && { ...old, tasks: change.action === 'create' ? [saved, ...old.tasks]
          : old.tasks.map(row => row.id === saved.id ? saved : row) })
      if (change.action === 'cancel') {
        void client.invalidateQueries({ queryKey: ['executions', saved.id] })
      }
      if (filter && saved.project_id !== filter) setParams({ project: saved.project_id })
      edit(null)
      ask('')
      void client.invalidateQueries({ queryKey: ['tasks'] })
    },
    onError() {
      void tasks.refetch()
      void projects.refetch()
    },
  })
  const rows = tasks.data?.tasks.filter(task => !filter || task.project_id === filter)
  const options = projects.data?.projects ?? []
  const busy = save.isPending
  const failed = tasks.isError || projects.isError

  return <main className="wrap">
    <div className="flex items-center justify-between flex-wrap gap-3 mb-4">
      <div>
        <p className="flex items-center gap-2"><ListChecks size={17} /> Local workspace</p>
        <h1>Tasks</h1>
      </div>
      {!editing && <button className="primary" disabled={!tasks.data || !options.length || failed || busy}
        onClick={() => { save.reset(); ask(''); edit('new') }}><Plus size={17} />New task</button>}
    </div>
    <p className="mb-5">The fixture and offline Codex return the same sample WorkoutSummary.tsx. All modes leave tasks pending. No live inference or charges.</p>
    {tasks.data && <WorkerControls state={control.data} token={tasks.data.token} />}
    {control.isError && <p role="alert">Worker status unavailable. Check the API connection.</p>}
    {failed && <div role="alert">Unable to refresh tasks or projects.{' '}
      <button onClick={() => { void tasks.refetch(); void projects.refetch() }}>Retry</button></div>}
    {(projects.isPending || tasks.isPending) && <p>Loading tasks…</p>}
    {save.error && <p role="alert" className="mb-3">{save.error.message}</p>}
    {editing ? <Editor projects={options} initialProject={filter} busy={busy}
      draft={editing === 'new' ? undefined : editing} save={save.mutate}
      close={() => { save.reset(); edit(null) }} />
      : rows && projects.data && <section className="grid grid-cols-1 gap-4">
        <label className="max-w-sm text-sm">Filter by project
          <select value={filter} onChange={e => setParams(e.target.value ? { project: e.target.value } : {})}>
            <option value="">All projects</option>
            {options.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        {!rows.length && <div className="panel text-center">
          <span className="icon mx-auto"><ListChecks size={20} /></span>
          <h3>No tasks yet</h3>
          {options.length ? <p>Create a task for an active team member.</p>
            : <Link to="/projects">Create a project first →</Link>}
        </div>}
        {rows.map(task => <article className="panel wrap-anywhere" key={task.id}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2>{task.title}</h2>
            <span className="badge" data-state={task.status}>{task.status}</span>
          </div>
          <p className="text-sm mt-1">{task.project_name} · {task.employee_name}
            {!task.eligible && ' · Assignee unavailable'}</p>
          <p className="whitespace-pre-wrap my-4">{task.description}</p>
          <strong className="criteria-label">Acceptance criteria</strong>
          <ul className="list-disc pl-5 mt-2 text-sm space-y-1">
            {task.acceptance_criteria.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
          {task.status !== 'cancelled' && task.status !== 'cancelling' && <fieldset disabled={busy} className="flex flex-wrap gap-2 mt-5">
            {confirm === task.id ? <>
              <button onClick={() => ask('')}>Keep task</button>
              <button className="danger" onClick={() => save.mutate({ action: 'cancel', task })}>Confirm cancellation</button>
            </> : <>
              {task.status === 'draft' && <>
                <button onClick={() => { save.reset(); ask(''); edit(task) }}>Edit draft</button>
                <button className="primary" disabled={!task.eligible}
                  onClick={() => save.mutate({ action: 'submit', task })}>Submit task</button>
              </>}
              <button className="danger" onClick={() => ask(task.id)}>Cancel task</button>
            </>}
          </fieldset>}
          {task.status !== 'draft' && <Simulation paused={control.isError || !control.data || control.data.paused} task={task} token={tasks.data!.token} />}
        </article>)}
      </section>}
  </main>
}
