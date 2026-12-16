import { useQuery } from '@tanstack/react-query'
import {
  ArrowUpRight, CircleCheck, CircleAlert, Database, Laptop,
  Layers3, RefreshCw, Server, type LucideIcon,
} from 'lucide-react'
import { checkSystem } from '../services/api'

function Service({ icon: Icon, name, state, endpoint }: {
  icon: LucideIcon, name: string, state?: string, endpoint: string
}) {
  return <article className="panel">
    <div className="flex items-center justify-between">
      <span className="icon"><Icon size={21} /></span>
      <span className="badge" data-state={state}>{state ?? 'Checking'}</span>
    </div>
    <h3>{name}</h3>
    <code>GET {endpoint}</code>
  </article>
}

export default function Dashboard() {
  const { data, dataUpdatedAt, isFetching, refetch } = useQuery({
    queryKey: ['system'], queryFn: checkSystem, refetchInterval: 15000,
  })
  const healthy = data?.api === 'Connected' && data.database === 'Connected'
  const StatusIcon = !data ? RefreshCw : healthy ? CircleCheck : CircleAlert
  const message = !data ? 'Checking services' :
    data.api !== 'Connected' ? 'API unavailable' :
    data.database === 'Unknown' ? 'Database status unknown' :
    healthy ? 'All systems operational' : 'Database unavailable'

  return <>
    <header><div className="wrap flex items-center justify-between">
      <div className="flex items-center gap-3">
        <span className="brand"><Layers3 size={22} /></span>
        <strong>AISC</strong><span className="divider" />Overview
      </div>
      <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">
        API docs <ArrowUpRight size={15} />
      </a>
    </div></header>
    <main className="wrap">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="flex items-center gap-2"><Laptop size={17} /> Local workspace</p>
          <h1>System overview</h1>
        </div>
        <button disabled={isFetching} onClick={() => void refetch()}>
          <RefreshCw className={isFetching ? 'motion-safe:animate-spin' : ''} size={15} />
          Refresh
        </button>
      </div>
      <section className="banner" aria-live="polite">
        <div className="relative z-10">
          <StatusIcon size={30} color={healthy ? '#76efbf' : '#fff'} />
          <h2>{message}</h2>
          <p>{!data ? 'Waiting for the local API.' :
            data.api !== 'Connected' ? 'Check that FastAPI is running on port 8000.' :
            healthy ? 'Both local services are responding.' :
            data.database === 'Unknown' ? 'The readiness check returned no usable result.' :
            'The API is online. Check the PostgreSQL container.'}</p>
        </div>
        <div className="stack" aria-hidden="true"><i /><i /><i /></div>
      </section>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <h2>Services</h2>
        <p className="text-sm">Checks every 15 seconds</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Service icon={Server} name="FastAPI" endpoint="/health" state={data?.api} />
        <Service icon={Database} name="PostgreSQL" endpoint="/ready" state={data?.database} />
      </div>
      <dl className="grid gap-5 sm:grid-cols-3">
        <div><dt>Environment</dt><dd>Local development</dd></div>
        <div><dt>API version</dt><dd>{data?.version ?? '—'}</dd></div>
        <div><dt>Last check</dt><dd>{dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleTimeString() : '—'}</dd></div>
      </dl>
    </main>
  </>
}
