import TerminalHistory from './TerminalHistory'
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
  tasks: Task[]
  draft?: Task
  projects: Project[]
  initialProject: string
  save: (change: TaskChange) => void
  close: () => void
  busy: boolean
}

function Editor({ tasks, draft, projects, initialProject, save, close, busy }: EditorProps) {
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
      ...(!draft && field('parent') ? {depends_on:field('parent')} : {}),
      ...(!draft && field('source') ? {source:field('source')} : {}),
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
      {!draft && <details key={projectId} className="rounded-lg border border-slate-200 p-3">
        <summary className="cursor-pointer font-medium">Link a predecessor or import TSX (optional)</summary>
        <label className="mt-4 block">Wait for task
          <select name="parent"><option value="">No dependency</option>
            {tasks.filter(t=>t.project_id===projectId && !['cancelled','cancelling','planned'].includes(t.status)).map(t=>
              <option key={t.id} value={t.id}>{t.title} · {t.status}</option>)}
          </select>
        </label>
        <p className="my-3">A predecessor must be approved first. Terminal work stays in the external folder. Reimport changed files for local project tasks.</p>
        <label>Starting TSX<textarea rows={4} maxLength={4000} name="source" placeholder="Up to 4,000 characters"/></label>
      </details>}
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

function matchesStatus(task: Task, status: string) {
  const attempt = task.latest_attempt ?? ''
  if (status === 'running') return ['running', 'stopping'].includes(attempt)
  if (status === 'queued') return attempt === 'queued'
  if (status === 'failed') return task.status === 'pending' && ['failed', 'timed_out', 'interrupted'].includes(attempt)
  return !status || status === task.status
}

export default function Tasks() {
  const client = useQueryClient()
  const [params, setParams] = useSearchParams()
  const filter = params.get('project') ?? ''
  const status = params.get('status') ?? ''
  const [search, setSearch] = useState('')
  const term = search.trim().toLowerCase()
  function applyFilter(project: string, state: string) {
    setParams({...(project && {project}), ...(state && {status: state})})
  }
  const [editing, edit] = useState<Task | 'new' | null>(null)
  const [confirm, ask] = useState('')
  const projects = useQuery({ queryKey: ['projects'], queryFn: listProjects, retry: false })
  const control = useQuery({ queryKey: ['control'], queryFn: readControl, retry: false, refetchInterval: 2500 })
  const tasks = useQuery({
    queryKey: ['tasks'], queryFn: listTasks, retry: false,
    refetchInterval: query => query.state.data?.tasks.some(t => t.status === 'cancelling') ? 1000
      : ['running','queued','failed'].includes(status) ? 2500 : false,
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
      if (change.action==='create') setSearch('')
      if (change.action==='create' || (filter && saved.project_id !== filter)) setParams({ project: saved.project_id })
      edit(null)
      ask('')
      void client.invalidateQueries({ queryKey: ['tasks'] })
    },
    onError() {
      void tasks.refetch()
      void projects.refetch()
    },
  })
  const selected = params.get('task')
  const rows = tasks.data?.tasks.filter(task => {
    if (selected) return task.id === selected
    return (!filter || task.project_id === filter) && matchesStatus(task, status)
      && (!term || [task.title,task.description,task.project_name,task.employee_name].some(text => text?.toLowerCase().includes(term)))
  })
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
    <p className="mb-5">Use Work on project files for multi-file edits, or build a standalone React component and plan tasks. Each result needs your review. Simulations and fixtures are for diagnostics.</p>
    {tasks.data && <WorkerControls state={control.data} token={tasks.data.token} />}
    {control.isError && <p role="alert">Worker status unavailable. Check the API connection.</p>}
    {failed && <div role="alert">Unable to refresh tasks or projects.{' '}
      <button onClick={() => { void tasks.refetch(); void projects.refetch() }}>Retry</button></div>}
    {(projects.isPending || tasks.isPending) && <p>Loading tasks…</p>}
    {save.error && <p role="alert" className="mb-3">{save.error.message}</p>}
    {editing ? <Editor tasks={tasks.data?.tasks ?? []} projects={options} initialProject={filter} busy={busy}
      draft={editing === 'new' ? undefined : editing} save={save.mutate}
      close={() => { save.reset(); edit(null) }} />
      : rows && projects.data && <section className="grid grid-cols-1 gap-4">
        {selected ? <button className="justify-self-start" onClick={()=>{ setSearch(''); applyFilter(filter, '') }}>Show project tasks</button>
          : <div className="grid gap-3 sm:grid-cols-3 text-sm">
            <label>Search tasks
              <input type="search" placeholder="Task, project or employee" value={search} onChange={event => setSearch(event.target.value)}/>
            </label>
            <label>Filter by project
              <select value={filter} onChange={event => applyFilter(event.target.value, status)}>
                <option value="">All projects</option>
                {options.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
            <label>Filter by status
              <select value={status} onChange={event => applyFilter(filter, event.target.value)}>
                <option value="">All statuses</option>
                {['draft','pending','queued','running','failed','planned','completed','cancelling','cancelled'].map(state =>
                  <option key={state} value={state}>{state === 'failed' ? 'Failed attempts' : state[0].toUpperCase()+state.slice(1)}</option>)}
              </select>
            </label>
          </div>}
        {!rows.length && <div className="panel text-center">
          <span className="icon mx-auto"><ListChecks size={20} /></span>
          {status || term || selected ? <>
            <h3>No matching tasks</h3>
            <button className="mt-3" onClick={() => { setSearch(''); setParams({}) }}>Show all tasks</button>
          </> : <>
          <h3>No tasks yet</h3>
          {options.length ? <p>Create a task for an active team member.</p>
            : <Link to="/projects">Create a project first →</Link>}
          </>}
        </div>}
        {rows.map(task => <article className="panel wrap-anywhere" key={task.id}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2>{task.title}</h2>
            <span className="badge" data-state={task.status}>{task.status}</span>
          </div>
          <p className="text-sm mt-1">{task.project_name} · {task.employee_name}
            {!task.eligible && ' · Assignee unavailable'}</p>
          {task.depends_on && <p className="text-sm mt-2">Predecessor · <Link to={'/tasks?project='+task.project_id+'&task='+task.depends_on}>{tasks.data?.tasks.find(t=>t.id===task.depends_on)?.title}</Link></p>}
          {task.has_source && <p className="text-sm mt-2">Starting TSX attached</p>}
          <p className="whitespace-pre-wrap my-4">{task.description}</p>
          <strong className="criteria-label">Acceptance criteria</strong>
          <ul className="list-disc pl-5 mt-2 text-sm space-y-1">
            {task.acceptance_criteria.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
          {['pending','draft'].includes(task.status) && <fieldset disabled={busy} className="flex flex-wrap gap-2 mt-5">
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
          {task.has_terminal && <TerminalHistory task={task} token={tasks.data!.token}
            paused={control.isError || !control.data || control.data.paused} />}
          {task.status !== 'draft' && <Simulation project={options.find(p=>p.id===task.project_id)}
            blocked={!!task.depends_on && !tasks.data?.tasks.some(t=>t.id===task.depends_on && ['completed','planned'].includes(t.status))}
            paused={control.isError || !control.data || control.data.paused} task={task} token={tasks.data!.token} />}
        </article>)}
      </section>}
  </main>
}
