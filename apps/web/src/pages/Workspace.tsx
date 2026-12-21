import { Link } from 'react-router'
import { useMutation } from '@tanstack/react-query'
import { ArrowUpRight, ClipboardCheck, Cpu, SlidersHorizontal } from 'lucide-react'
import { useWorkspace, write } from '../services/workspace'

export function Operations({reviews = false}: {reviews?: boolean}) {
  const {data, isError} = useWorkspace()
  if (isError) return <p role="alert">Could not refresh workspace activity.</p>
  if (!data) return <p>Loading workspace…</p>
  const activity = reviews ? data.activity.filter(row => row.status === 'review') : data.activity.slice(0, 8)
  const metrics = [
    ['Active employees',data.employees,'employees'], ['Projects',data.projects,'projects'],
    ['Running',data.running,'tasks?status=running'], ['Queued',data.queued,'tasks?status=queued'],
    ['Pending tasks',data.pending,'tasks?status=pending'], ['Completed',data.completed,'tasks?status=completed'],
    ['Failed attempts¹',data.failed,'tasks?status=failed'], ['For review',data.reviews,'reviews'],
  ]
  return <section className="mb-8">
    {!reviews && <>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-4">
        {metrics.map(([label,value,path]) => <Link key={label} to={'/'+path} className="metric">
          <span>{label}</span><b>{value}</b>
        </Link>)}
      </div>
      <div className="flex flex-wrap gap-3 items-center justify-between mb-6 text-sm">
        <p>¹ Latest attempt on pending tasks</p>
        <Link to="/settings"><Cpu size={16}/>{data.today} / {data.daily_limit} local runs today · CLI usage excluded</Link>
      </div>
      <h2 className="mb-3">Recent task activity</h2>
    </>}
    <div className="panel activity">
      {!activity.length && <div className="p-6">
        <p>{reviews ? 'No work awaiting review.' : 'Create an employee, assign a project, then submit a task.'}</p>
        <Link className="mt-3" to={reviews ? '/tasks' : '/employees'}>{reviews ? 'View tasks' : 'Open employees'} →</Link>
      </div>}
      {activity.map(row => <Link className="activity-row" key={row.id}
        to={'/tasks?project='+row.project_id+'&task='+row.task}>
        <span className="min-w-0 flex-1 wrap-anywhere">{row.title}
          <small className="block mt-1 text-slate-500">{row.project} · {row.employee} · {row.runtime==='inspect-claude'?'Claude Code':row.runtime==='inspect-codex'?'Codex':row.runtime} · {new Date(row.at).toLocaleString()}</small>
        </span>
        <span className="badge" data-state={row.status}>{row.status}</span><ArrowUpRight size={16}/>
      </Link>)}
    </div>
  </section>
}

export function Reviews() {
  return <main className="wrap">
    <p className="flex gap-2 items-center"><ClipboardCheck size={18}/> Founder decisions</p>
    <h1>Reviews</h1>
    <p className="mt-2 mb-6">Open a task to inspect the result, confirm its criteria or request a revision.</p>
    <Operations reviews/>
  </main>
}

export function Settings() {
  const summary = useWorkspace()
  const data = summary.data
  const save = useMutation({
    mutationFn: (limit:number) => write('workspace', data!.token, {daily_limit:limit,previous:data!.daily_limit}, 'PUT'),
    onSuccess: () => summary.refetch(),
  })
  return <main className="wrap">
    <p className="flex gap-2 items-center"><SlidersHorizontal size={17}/> Local workspace</p>
    <h1>Settings</h1>
    <div className="grid sm:grid-cols-2 gap-4 mt-6">
      <section className="panel editor">
        <h2>Local inference</h2>
        <p className="mt-3 mb-5">Qwen2.5 Coder 1.5B · CPU only · $0 provider spend</p>
        {summary.isError && <p role="alert">Limits unavailable</p>}
        {data && <form key={data.daily_limit} onSubmit={e=>{
          e.preventDefault()
          save.mutate(Number(new FormData(e.currentTarget).get('limit')))
        }}>
          <label>Daily local attempt limit<input name="limit" type="number" min="0" max="500" required
            defaultValue={data.daily_limit} onChange={()=>save.reset()}/></label>
          <p className="mt-3">{data.today} used today. Resets at midnight UTC. Zero blocks new local AI runs.</p>
          <button className="primary my-4" disabled={save.isPending}>Save limit</button>
          {save.isSuccess && <p role="status">Limit saved.</p>}
          {save.error && <p role="alert">{save.error.message}</p>}
          <p>Offline Codex has recorded {data.synthetic} synthetic tokens. Set its limit per employee.</p>
        </form>}
      </section>
      <section className="panel editor">
        <h2>Local worker safeguards</h2>
        <ul className="grid gap-4 my-5">
          <li>One execution at a time · two manual retries</li>
          <li>180 seconds for local AI · 30 seconds for simulations</li>
          <li>No outbound network or repository mounts</li>
          <li>Generated source is checked without running it</li>
          <li>External Terminal sessions have separate access and billing</li>
        </ul>
        <Link to="/tasks">Open emergency controls →</Link>
      </section>
    </div>
  </main>
}
