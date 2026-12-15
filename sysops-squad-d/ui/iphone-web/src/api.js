// Same-origin calls only: nginx forwards /svc/<service>/... to that Ticketing service.
const base = () => ((window.__SYSOPS_CONFIG__ && window.__SYSOPS_CONFIG__.apiBase) || '/svc').replace(/\/$/, '')

async function call(path, options = {}) {
  const res = await fetch(`${base()}${path}`, { headers: { Accept: 'application/json' }, ...options })
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json()
}

export const api = {
  listTickets: () => call('/ticket-completion/tickets'),
  getTicket: (key) => call(`/ticket-completion/tickets/${key}`),
  completeTicket: (key) => call(`/ticket-completion/tickets/${key}/complete`, { method: 'POST' }),
  listExperts: () => call('/assignment/experts'),
}
