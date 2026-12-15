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
    case 'RECEIVED':
      return 'warn'
    default:
      return 'neutral'
  }
}

const Badge = ({ status }) => <span className={`badge ${statusClass(status)}`}>{status}</span>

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

function fmt(ts) {
  if (!ts) return 'n/a'
  const d = new Date(ts)
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString()
}

export default function App() {
  const [theme, toggleTheme] = useTheme()
  const [tickets, setTickets] = useState([])
  const [experts, setExperts] = useState({})
  const [selectedKey, setSelectedKey] = useState(null)
  const [filter, setFilter] = useState('open')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState('')

  const reload = useCallback(async () => {
    const [ts, xs] = await Promise.allSettled([api.listTickets(), api.listExperts()])
    setError(ts.status === 'rejected' ? ts.reason.message : '')
    setTickets(ts.status === 'fulfilled' ? ts.value : [])
    if (xs.status === 'fulfilled') setExperts(Object.fromEntries(xs.value.map((x) => [x.id, x])))
  }, [])

  useEffect(() => {
    reload()
    const id = setInterval(reload, REFRESH_MS)
    return () => clearInterval(id)
  }, [reload])

  const visible = tickets.filter((t) => (filter === 'open' ? t.status !== 'COMPLETE' : true))
  const selected = tickets.find((t) => t.ticketKey === selectedKey) || null

  const complete = async () => {
    if (!selected) return
    setBusy(true)
    setDone('')
    try {
      const t = await api.completeTicket(selected.ticketKey)
      setDone(`Ticket ${t.ticketKey} is ${t.status}; ${t.expertId || 'the expert'} is available again.`)
      await reload()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="phone-wrap">
      <div className="phone">
        <div className="notch" />
        <div className="screen">
          <div className="titlebar">
            <h1>Sysops Squad: expert handset</h1>
            <button className="toggle" type="button" onClick={toggleTheme} aria-label="Toggle theme">
              {theme === 'dark' ? 'Light' : 'Dark'}
            </button>
          </div>
          <div className="tabs">
            <button className={`ghost ${filter === 'open' ? 'active' : ''}`} type="button" onClick={() => setFilter('open')}>
              Open
            </button>
            <button className={`ghost ${filter === 'all' ? 'active' : ''}`} type="button" onClick={() => setFilter('all')}>
              All
            </button>
          </div>
          {error && <div className="error">{error}</div>}
          <div className="list" role="list">
            {visible.length === 0 && <div className="empty">No {filter === 'open' ? 'open ' : ''}tickets.</div>}
            {visible.map((t) => (
              <div
                key={t.ticketKey}
                role="listitem"
                className={`ticket-card ${t.ticketKey === selectedKey ? 'selected' : ''}`}
                onClick={() => {
                  setSelectedKey(t.ticketKey)
                  setDone('')
                }}
              >
                <div className="k">
                  <code>{t.ticketKey}</code>
                  <Badge status={t.status} />
                </div>
                <div>{t.description}</div>
                <div className="muted">
                  {t.location} {t.expertId ? `(${t.expertId})` : ''}
                </div>
              </div>
            ))}
          </div>
          {selected ? (
            <div className="detail">
              <dl>
                <dt>Ticket</dt>
                <dd>
                  <code>{selected.ticketKey}</code>
                </dd>
                <dt>Status</dt>
                <dd>
                  <Badge status={selected.status} />
                </dd>
                <dt>Customer</dt>
                <dd>
                  {selected.customerName || selected.customerId}
                  {selected.customerEmail ? ` (${selected.customerEmail})` : ''}
                </dd>
                <dt>Location</dt>
                <dd>{selected.location}</dd>
                <dt>Problem</dt>
                <dd>{selected.description}</dd>
                <dt>Expert</dt>
                <dd>
                  {selected.expertId ? (
                    <>
                      <code>{selected.expertId}</code>
                      {experts[selected.expertId] ? ` ${experts[selected.expertId].name}` : ''}
                    </>
                  ) : (
                    <span className="muted">none assigned</span>
                  )}
                </dd>
                <dt>Received</dt>
                <dd>{fmt(selected.receivedAt)}</dd>
                <dt>Assigned</dt>
                <dd>{fmt(selected.assignedAt)}</dd>
                <dt>Completed</dt>
                <dd>{fmt(selected.completedAt)}</dd>
              </dl>
              <div style={{ marginTop: 12 }}>
                {selected.status === 'COMPLETE' ? (
                  <span className="muted">This ticket is complete.</span>
                ) : (
                  <button className="primary" type="button" disabled={busy} onClick={complete} style={{ width: '100%' }}>
                    Complete ticket
                  </button>
                )}
              </div>
              {done && <p className="muted">{done}</p>}
            </div>
          ) : (
            <div className="empty">Select a ticket to view it.</div>
          )}
        </div>
      </div>
    </div>
  )
}
