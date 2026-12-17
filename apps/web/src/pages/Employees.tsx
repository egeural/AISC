import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Plus, Users } from 'lucide-react'
import { directory, saveEmployee, type Employee, type Profile } from '../services/employees'

const queryKey = ['employees']

function Editor({ employee, token, close }: {
  employee?: Employee, token: string, close: () => void
}) {
  const client = useQueryClient()
  const [confirming, confirm] = useState(false)
  const archived = employee?.status === 'archived'
  const save = useMutation({
    mutationFn: (changes: Profile | Pick<Employee, 'status'>) =>
      saveEmployee(token, changes, employee),
    onSuccess: (saved) => {
      client.setQueryData<Awaited<ReturnType<typeof directory>>>(queryKey, previous =>
        previous && {
          ...previous,
          employees: employee
            ? previous.employees.map(row => row.id === saved.id ? saved : row)
            : [saved, ...previous.employees],
        })
      void client.invalidateQueries({ queryKey })
      void client.invalidateQueries({ queryKey: ['tasks'] })
      close()
    },
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const read = (key: string) => String(fields.get(key) ?? '').trim()
    const limit = Number(read('offline_token_limit'))
    save.mutate({
      local_enabled: fields.has('local_enabled'),
      ...(employee || limit ? { offline_token_limit: limit } : {}),
      name: read('name'), role: read('role'),
      instructions: read('instructions'), personality: read('personality'),
    })
  }

  return <section className="panel editor">
    <div className="flex items-center justify-between gap-2 mb-6">
      <h2>{archived ? 'Archived employee' : employee ? 'Edit employee' : 'New employee'}</h2>
      <button disabled={save.isPending} onClick={close}>{archived ? 'Back' : 'Cancel'}</button>
    </div>
    <form onSubmit={submit}>
      <fieldset disabled={save.isPending || confirming} className="grid gap-5">
        <div className="grid gap-5 sm:grid-cols-2">
          <label>Name<input name="name" autoFocus required maxLength={100} pattern=".*\S.*"
            placeholder="Alex" readOnly={archived} defaultValue={employee?.name} /></label>
          <label>Role<input name="role" required maxLength={120} pattern=".*\S.*"
            placeholder="Frontend Engineer" readOnly={archived} defaultValue={employee?.role} /></label>
        </div>
        <label>Personality (optional)
          <textarea name="personality" rows={2} maxLength={2000} readOnly={archived}
            placeholder="Precise, pragmatic and detail-oriented." defaultValue={employee?.personality} />
        </label>
        <label>System instructions
          <textarea name="instructions" rows={6} required maxLength={12000}
            placeholder="Describe responsibilities and working guidelines. Leave out credentials."
            readOnly={archived} defaultValue={employee?.instructions} />
        </label>
        <label className="team-choice">
          <input type="checkbox" name="local_enabled" disabled={archived} defaultChecked={employee?.local_enabled ?? true}/>
          Allow local AI planning and React generation · Qwen2.5 Coder
        </label>
        <label>Offline Codex token limit
          <input name="offline_token_limit" type="number" min={0} max={1000000} required
            readOnly={archived} defaultValue={employee?.offline_token_limit ?? 0} />
          <span className="text-sm font-normal">Zero disables Codex. Each offline attempt reserves 160 synthetic tokens
            against this lifetime limit. No provider or charges.</span>
        </label>
        {!archived && <button className="primary justify-self-end">
          {save.isPending ? 'Saving…' : employee ? 'Save changes' : 'Create employee'}
        </button>}
      </fieldset>
    </form>
    {employee && !archived && <div className="mt-6 border-t border-slate-200 pt-5">
      {confirming ? <p>Archive {employee.name}? This keeps the profile permanently read-only.</p>
        : <p>Status changes discard unsaved edits.</p>}
      <div className="flex flex-wrap gap-3 mt-3">
        {confirming ? <>
          <button disabled={save.isPending} onClick={() => confirm(false)}>Keep employee</button>
          <button className="danger" disabled={save.isPending}
            onClick={() => save.mutate({status: 'archived'})}>Confirm archive</button>
        </> : <>
          <button disabled={save.isPending} onClick={() =>
            save.mutate({status: employee.status === 'active' ? 'disabled' : 'active'})}>
            {employee.status === 'active' ? 'Disable' : 'Enable'}
          </button>
          <button className="danger" disabled={save.isPending} onClick={() => confirm(true)}>Archive</button>
        </>}
      </div>
    </div>}
    {save.error && <p role="alert" className="mt-4">{save.error.message}</p>}
  </section>
}

export default function Employees() {
  const { data, isError, refetch } = useQuery({ queryKey, queryFn: directory, retry: false })
  const [selected, select] = useState<Employee | 'new' | null>(null)
  const [archive, setArchive] = useState(false)
  const rows = data?.employees.filter(row => (row.status === 'archived') === archive)
  return <main className="wrap">
    <div className="flex items-center justify-between flex-wrap gap-3 mb-7">
      <div>
        <p className="flex items-center gap-2"><Users size={17} /> Local workspace</p>
        <h1>Employees</h1>
      </div>
      {!selected && <button className="primary" disabled={!data || isError}
        onClick={() => { setArchive(false); select('new') }}><Plus size={17} />New employee</button>}
    </div>
    {isError && <div role="alert" className="mb-4">Directory unavailable.{' '}
      <button onClick={() => void refetch()}>Retry</button></div>}
    {!data && !isError && <p>Loading employees…</p>}
    {data && (selected
      ? <Editor employee={selected === 'new' ? undefined : selected}
          token={data.token} close={() => select(null)} />
      : <section>
        <div className="flex gap-2 mb-5">
          <button aria-pressed={!archive} onClick={() => setArchive(false)}>Directory</button>
          <button aria-pressed={archive} onClick={() => setArchive(true)}>Archived</button>
        </div>
        {!rows?.length && <div className="panel text-center">
          <span className="icon mx-auto"><Users size={20} /></span>
          <h3>{archive ? 'No archived employees' : 'No employees yet'}</h3>
          {!archive && <p>Create your first employee to define their role and instructions.</p>}
        </div>}
        {rows?.map(row => <button className="employee" key={row.id} onClick={() => select(row)}>
          <span className="icon shrink-0">{Array.from(row.name)[0].toUpperCase()}</span>
          <span className="min-w-0 flex-1 text-left">
            <span className="block truncate font-semibold text-base">{row.name}</span>
            <span className="block truncate text-slate-600 font-normal">{row.role}</span>
          </span>
          <span className="badge capitalize" data-state={row.status}>{row.status}</span>
          <ChevronRight size={16} />
        </button>)}
      </section>)}
  </main>
}
