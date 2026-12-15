// All calls are same-origin: the page's own nginx forwards /svc/<service>/... to that service
// over cluster DNS. No host:port is hardcoded; the base path can be overridden at runtime via
// /config.js (apiBase).
const base = () => ((window.__SYSOPS_CONFIG__ && window.__SYSOPS_CONFIG__.apiBase) || '/svc').replace(/\/$/, '')

async function call(path, options = {}) {
  const res = await fetch(`${base()}${path}`, {
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    ...options,
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = body.detail ? JSON.stringify(body.detail) : body.message || detail
    } catch {
      // not JSON
    }
    throw new Error(`${res.status} ${detail}`)
  }
  return res.status === 204 ? null : res.json()
}

export const api = {
  registerCustomer: (c) => call('/registration/customers', { method: 'POST', body: JSON.stringify(c) }),
  listCustomers: () => call('/profile/customers'),
  updateCustomer: (id, patch) => call(`/profile/customers/${id}`, { method: 'PUT', body: JSON.stringify(patch) }),
  createTicket: (t) => call('/ticket-creation/tickets', { method: 'POST', body: JSON.stringify(t) }),
  listCustomerTickets: () => call('/ticket-creation/tickets'),
  listTicketingTickets: () => call('/ticket-completion/tickets'),
  listExperts: () => call('/assignment/experts'),
  listNotifications: () => call('/notification/notifications'),
}
