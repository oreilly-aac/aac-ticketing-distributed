import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { applyTheme, persistTheme, resolveInitialTheme } from './theme.js'

const REFRESH_MS = 3000

function statusClass(status) {
  switch (status) {
    case 'COMPLETE':
      return 'ok'
    case 'ASSIGNED':
      return 'info'
    case 'UNASSIGNED':
      return 'danger'
    case 'AVAILABLE':
      return 'ok'
    case 'RECEIVED':
    case 'CREATED':
      return 'warn'
    default:
      return 'neutral'
  }
}

function Badge({ status }) {
  return <span className={`badge ${statusClass(status)}`}>{status}</span>
}

function useTheme() {
  const [theme, setTheme] = useState(resolveInitialTheme)
  useEffect(() => applyTheme(theme), [theme])
  const toggle = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    persistTheme(next)
    setTheme(next)
  }
  return [theme, toggle]
}

// ---------------------------------------------------------------- Customers
function CustomersArea({ customers, reload }) {
  const blank = { name: '', city: '', state: '', email: '' }
  const [form, setForm] = useState(blank)
  const [editing, setEditing] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const field = (k) => ({ value: form[k], onChange: (e) => setForm({ ...form, [k]: e.target.value }) })

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      if (editing) {
        await api.updateCustomer(editing, form)
      } else {
        await api.registerCustomer(form)
      }
      setForm(blank)
      setEditing(null)
      await reload()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const startEdit = (c) => {
    setEditing(c.id)
    setForm({ name: c.name, city: c.city, state: c.state, email: c.email })
  }

  return (
    <section className="area" aria-labelledby="customers-h">
      <h2 id="customers-h">Customers</h2>
      <form className="stack" onSubmit={submit}>
        <input placeholder="Name" required {...field('name')} />
        <div className="row">
          <input placeholder="City" required {...field('city')} />
          <input placeholder="State (e.g. TX)" required {...field('state')} />
        </div>
        <input placeholder="Email" type="email" required {...field('email')} />
        <div className="row">
          <button className="primary" disabled={busy} type="submit">
            {editing ? 'Update profile' : 'Register customer'}
          </button>
          {editing && (
            <button
              type="button"
              className="ghost"
              onClick={() => {
                setEditing(null)
                setForm(blank)
              }}
            >
              Cancel
            </button>
          )}
        </div>
        {error && <div className="error">{error}</div>}
      </form>
      {customers.length === 0 ? (
        <div className="empty">No customers yet. Register one above.</div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Id</th>
              <th>Name</th>
              <th>Location</th>
              <th>Email</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {customers.map((c) => (
              <tr key={c.id} className={editing === c.id ? 'selected' : ''}>
                <td>
                  <code>{c.id}</code>
                </td>
                <td>{c.name}</td>
                <td>
                  {c.city}, {c.state}
                </td>
                <td>{c.email}</td>
                <td>
                  <button className="ghost" type="button" onClick={() => startEdit(c)}>
                    Edit
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

// ------------------------------------------------------------------ Tickets
function TicketsArea({ customers, tickets, reload }) {
  const [form, setForm] = useState({ customer_id: '', description: '', location: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!form.customer_id && customers.length > 0) {
      setForm((f) => ({ ...f, customer_id: customers[0].id }))
    }
  }, [customers, form.customer_id])

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body = { customer_id: form.customer_id, description: form.description }
      if (form.location.trim()) body.location = form.location.trim()
      await api.createTicket(body)
      setForm((f) => ({ ...f, description: '', location: '' }))
      await reload()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="area" aria-labelledby="tickets-h">
      <h2 id="tickets-h">Tickets</h2>
      <form className="stack" onSubmit={submit}>
        <select
          required
          value={form.customer_id}
          onChange={(e) => setForm({ ...form, customer_id: e.target.value })}
          disabled={customers.length === 0}
        >
          {customers.length === 0 && <option value="">Register a customer first</option>}
          {customers.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.id})
            </option>
          ))}
        </select>
        <input
          placeholder="Describe the problem"
          required
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
        <input
          placeholder="Location (defaults to the customer's city, state)"
          value={form.location}
          onChange={(e) => setForm({ ...form, location: e.target.value })}
        />
        <button className="primary" disabled={busy || customers.length === 0} type="submit">
          Create ticket
        </button>
        {error && <div className="error">{error}</div>}
      </form>
      {tickets.length === 0 ? (
        <div className="empty">No tickets yet.</div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Key</th>
              <th>Customer</th>
              <th>Description</th>
              <th>Location</th>
              <th>Status</th>
              <th>Expert</th>
            </tr>
          </thead>
          <tbody>
            {tickets.map((t) => (
              <tr key={t.ticket_key}>
                <td>
                  <code>{t.ticket_key}</code>
                </td>
                <td>{t.customer_name || t.customer_id}</td>
                <td>{t.description}</td>
                <td>{t.location}</td>
                <td>
                  <Badge status={t.ticketing_status || t.status} />
                </td>
                <td>{t.expert_id ? <code>{t.expert_id}</code> : <span className="muted">none</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted">
        Status and expert come from the Ticketing domain and update as the ticket moves through
        assignment (refreshes every {REFRESH_MS / 1000}s).
      </p>
    </section>
  )
}

// ------------------------------------------------------------------ Experts
function ExpertsArea({ experts }) {
  return (
    <section className="area" aria-labelledby="experts-h">
      <h2 id="experts-h">Experts</h2>
      {experts.length === 0 ? (
        <div className="empty">No experts loaded (is assignment-service up?).</div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Id</th>
              <th>Name</th>
              <th>Location</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {experts.map((x) => (
              <tr key={x.id}>
                <td>
                  <code>{x.id}</code>
                </td>
                <td>{x.name}</td>
                <td>{x.location}</td>
                <td>
                  <Badge status={x.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted">
        An expert is ASSIGNED while working a ticket and AVAILABLE again once it is completed
        from the handset SPA. With every expert assigned, new tickets stay UNASSIGNED.
      </p>
    </section>
  )
}

// --------------------------------------------------------------------- App
export default function App() {
  const [theme, toggleTheme] = useTheme()
  const [customers, setCustomers] = useState([])
  const [tickets, setTickets] = useState([])
  const [experts, setExperts] = useState([])
  const [loadError, setLoadError] = useState('')

  const reload = useCallback(async () => {
    const results = await Promise.allSettled([
      api.listCustomers(),
      api.listCustomerTickets(),
      api.listTicketingTickets(),
      api.listExperts(),
    ])
    const [cs, customerTickets, ticketingTickets, xs] = results
    const errors = results.filter((r) => r.status === 'rejected').map((r) => r.reason.message)
    setLoadError(errors.join('; '))
    const customerList = cs.status === 'fulfilled' ? cs.value : []
    setCustomers(customerList)
    const byId = Object.fromEntries(customerList.map((c) => [c.id, c]))
    const ticketingByKey = Object.fromEntries(
      (ticketingTickets.status === 'fulfilled' ? ticketingTickets.value : []).map((t) => [t.ticketKey, t]),
    )
    // The customer's view (customer-db) joined in the browser with the ticketing view
    // (ticketing-db) on the shared ticket key. The two databases are never joined server-side.
    setTickets(
      (customerTickets.status === 'fulfilled' ? customerTickets.value : []).map((t) => {
        const tv = ticketingByKey[t.ticket_key]
        return {
          ...t,
          customer_name: byId[t.customer_id] ? byId[t.customer_id].name : null,
          ticketing_status: tv ? tv.status : null,
          expert_id: tv ? tv.expertId : null,
        }
      }),
    )
    setExperts(xs.status === 'fulfilled' ? xs.value : [])
  }, [])

  useEffect(() => {
    reload()
    const id = setInterval(reload, REFRESH_MS)
    return () => clearInterval(id)
  }, [reload])

  return (
    <>
      <header className="header">
        <div>
          <h1 style={{ display: 'inline' }}>Sysops Squad D</h1>
          <span className="sub">customer web UI</span>
        </div>
        <button className="toggle" type="button" onClick={toggleTheme} aria-label="Toggle theme">
          {theme === 'dark' ? 'Light theme' : 'Dark theme'}
        </button>
      </header>
      {loadError && <div className="error" style={{ padding: '8px 24px' }}>Some data could not be loaded: {loadError}</div>}
      <main className="areas">
        <CustomersArea customers={customers} reload={reload} />
        <TicketsArea customers={customers} tickets={tickets} reload={reload} />
        <ExpertsArea experts={experts} />
      </main>
      <footer className="footer">
        Customer domain (Python) on the left and middle, Ticketing domain (Java) on the right. The
        handoff between them is an asynchronous message, so a new ticket shows CREATED first and
        ASSIGNED a moment later.
      </footer>
    </>
  )
}
