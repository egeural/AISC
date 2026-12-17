import { ProjectFiles } from './ProjectFiles'
import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FolderKanban, Pencil, Plus, Users } from 'lucide-react'
import { Link } from 'react-router'
import { directory } from '../services/employees'
import { listProjects, saveProject, type Project, type ProjectDraft } from '../services/projects'

const queryKey = ['projects']

type Entry = { id: string, title: string, task: string, runtime: string, status: string,
  employee: string, at: string, file: {name: string, id: string} | null }

function ProjectHistory({ id }: { id: string }) {
  const [open, setOpen] = useState(false)
  const history = useQuery({
    queryKey: ['activity', id], enabled: open, refetchInterval: open ? 5000 : false, retry: false,
    queryFn: async (): Promise<Entry[]> => {
      const res = await fetch('/api/v1/projects/'+id+'/activity', {cache:'no-store', signal:AbortSignal.timeout(6000)})
      if (!res.ok) throw Error('History unavailable.')
      return res.json()
    },
  })
  return <details className="mt-4 text-sm" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary className="cursor-pointer font-medium">Activity and files</summary>
    {history.isError && <p role="alert">History unavailable.</p>}
    {open && history.isPending && <p>Loading…</p>}
    {history.data?.length===0 && <p className="mt-3">No attempts yet.</p>}
    {history.data?.map(entry=><div key={entry.id} className="mt-4 flex flex-wrap items-center justify-between gap-3">
      <div>
        <Link to={'/tasks?project='+id+'&task='+entry.task}>{entry.title} · {entry.status}</Link>
        <p className="text-xs">{entry.employee} · {entry.runtime} · {new Date(entry.at).toLocaleString()}</p>
      </div>
      {entry.file && <a download={entry.file.name} href={'/api/v1/artifacts/'+entry.file.id+'/content'}>{entry.file.name} ↓</a>}
    </div>)}
  </details>
}

function ProjectEditor({ project, token, close }: {
  project?: Project, token: string, close: () => void
}) {
  const client = useQueryClient()
  const employees = useQuery({ queryKey: ['employees'], queryFn: directory, retry: false })
  const [ids, setIds] = useState(() => project?.members.map(member => member.id) ?? [])
  const save = useMutation({
    mutationFn: (draft: ProjectDraft) => saveProject(token, draft, project),
    onSuccess: saved => {
      client.setQueryData<Awaited<ReturnType<typeof listProjects>>>(queryKey, old =>
        old && { ...old, projects: project
          ? old.projects.map(row => row.id === saved.id ? saved : row)
          : [saved, ...old.projects] })
      void client.invalidateQueries({ queryKey })
      close()
    },
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    save.mutate({
      name: String(form.get('name')).trim(),
      objective: String(form.get('objective')).trim(),
      employee_ids: ids,
    })
  }

  const choices = employees.data?.employees.filter(employee =>
    employee.status === 'active' || project?.members.some(member => member.id === employee.id))
  return <form className="panel editor" onSubmit={submit}>
    <fieldset className="grid gap-5 min-w-0" disabled={save.isPending}>
      <h2>{project ? 'Edit project' : 'New project'}</h2>
      <label>Project name
        <input name="name" required autoFocus maxLength={120} pattern=".*\S.*"
          defaultValue={project?.name} placeholder="Sandbox" />
      </label>
      <label>Objective
        <textarea name="objective" required maxLength={8000} rows={4}
          defaultValue={project?.objective} placeholder="What should this project achieve?" />
      </label>
      <fieldset className="min-w-0">
        <legend className="font-semibold mb-1">Project team · {ids.length} selected</legend>
        <p className="mb-3">Only active employees can join. You can also start with an empty team.</p>
        {employees.isPending && <p>Loading employees…</p>}
        {employees.isError && <div role="alert">Employee directory unavailable.{' '}
          <button type="button" onClick={() => void employees.refetch()}>Retry</button>
        </div>}
        {choices?.length === 0 && <Link to="/employees">Go to Employees to add or enable a team member →</Link>}
        <div className="grid gap-2 sm:grid-cols-2">
          {choices?.map(employee => {
            const checked = ids.includes(employee.id)
            return <label className="team-choice" key={employee.id}>
              <input type="checkbox" checked={checked}
                onChange={() => setIds(checked ? ids.filter(id => id !== employee.id) : [...ids, employee.id])} />
              <span>{employee.name}<span className="block font-normal text-slate-600">{employee.role}</span>
                {employee.status !== 'active' &&
                  <span className="text-amber-800">Unavailable ({employee.status})</span>}
              </span>
            </label>
          })}
        </div>
      </fieldset>
      {save.error && <p role="alert">{save.error.message}</p>}
      <div className="flex gap-3 justify-end">
        <button type="button" onClick={close}>Cancel</button>
        <button className="primary" disabled={!employees.data || employees.isError}>
          {save.isPending ? 'Saving…' : project ? 'Save changes' : 'Create project'}
        </button>
      </div>
    </fieldset>
  </form>
}

export default function Projects() {
  const { data, isError, refetch } = useQuery({ queryKey, queryFn: listProjects, retry: false })
  const [editing, edit] = useState<Project | 'new' | null>(null)
  return <main className="wrap">
    <div className="flex items-center justify-between flex-wrap gap-3 mb-7">
      <div>
        <p className="flex items-center gap-2"><FolderKanban size={17} /> Local workspace</p>
        <h1>Projects</h1>
      </div>
      {!editing && <button className="primary" disabled={!data || isError}
        onClick={() => edit('new')}><Plus size={17} />New project</button>}
    </div>
    {isError && <div role="alert" className="mb-4">Projects unavailable.{' '}
      <button onClick={() => void refetch()}>Retry</button></div>}
    {!data && !isError && <p>Loading projects…</p>}
    {data && (editing
      ? <ProjectEditor token={data.token} project={editing === 'new' ? undefined : editing}
          close={() => edit(null)} />
      : <div className="grid gap-4">
        {!data.projects.length && <div className="panel text-center">
          <span className="icon mx-auto"><FolderKanban size={20} /></span>
          <h3>No projects yet</h3>
          <p>Create a project to set an objective and choose a team.</p>
        </div>}
        {data.projects.map(project => <article key={project.id} className="panel wrap-anywhere">
          <div className="flex items-center justify-between gap-4 mb-3">
            <h2>{project.name}</h2>
            <button onClick={() => edit(project)}><Pencil size={14} />Edit</button>
          </div>
          <p className="whitespace-pre-wrap">{project.objective}</p>
          <div className="mt-5 pt-4 border-t border-slate-200 flex flex-wrap items-center gap-3 text-sm">
            <Link className="text-indigo-700" to={`/tasks?project=${project.id}`}>View tasks →</Link>
            <span className="inline-flex gap-2 items-center font-medium"><Users size={16} />Team</span>
            {!project.members.length && <p>No employees assigned</p>}
            {project.members.map(member => <span key={member.id} className="rounded-lg bg-slate-100 px-3 py-2">
              <b>{member.name}</b> · {member.role}
              {member.status !== 'active' &&
                <span className="text-amber-800"> · Unavailable ({member.status})</span>}
            </span>)}
          </div>
          <ProjectFiles id={project.id} token={data.token}/>
          <ProjectHistory id={project.id}/>
        </article>)}
      </div>)}
  </main>
}
