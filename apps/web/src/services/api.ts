async function probe(path: '/health' | '/ready') {
  try {
    const response = await fetch(path, {
      cache: 'no-store',
      signal: AbortSignal.timeout(5000),
    })
    return { status: response.status, body: await response.json() }
  } catch {
    return null
  }
}

export async function checkSystem() {
  const [health, ready] = await Promise.all([probe('/health'), probe('/ready')])
  const api = health?.status === 200 && health.body?.status === 'ok'
  const database = ready?.status === 200 && ready.body?.database === 'connected'
    ? 'Connected'
    : ready?.status === 503 && ready.body?.database === 'unavailable'
      ? 'Unavailable' : 'Unknown'
  return {
    api: api ? 'Connected' : 'Unavailable',
    version: api && typeof health.body.version === 'string' ? health.body.version : null,
    database,
  }
}
