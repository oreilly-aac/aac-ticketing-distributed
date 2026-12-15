# Sysops Squad D - ADL

These files are the Architecture Definition Language (ADL) description of the running,
distributed **Sysops Squad D** system, in the dialect from the book's ADL reference. Unlike
the Sysops Squad M ADL (which governs code STRUCTURE at build time), these govern the
RUNNING system: an AI agent reads an ADL, observes the live system through the read-only MCP
tools in [`../mcp-tools/`](../mcp-tools/), and reports PASS or FAIL. **The agent IS the
fitness function.**

The directory is organized by PURPOSE, not a single flat list. `actual/` is the
authoritative architecture of the deployed system; the other folders hold quality-attribute
capabilities, teaching contrasts, and an alternative design.

## Layout

| Directory | What it holds |
|---|---|
| [`actual/`](actual/) | The authoritative architecture of the running `sysops-d` app - the definitions the live system is validated against. |
| [`responsiveness/`](responsiveness/) | Runtime quality-attribute capabilities (responsiveness, scalability) at escalating scope. |
| [`coupling/`](coupling/) | The static/dynamic coupling teaching set: pass-vs-fail saga variants and a quantum-boundary example. |
| [`orchestration/`](orchestration/) | An alternative design - the same saga coordinated by an orchestrator instead of choreography. Not deployed; kept for contrast. |
| [`archive/`](archive/) | Superseded, pre-quantum flat ADLs kept for reference. |

Every ADL binds to the physical system with `DEFINE SYSTEM Sysops Squad D AS sysops-d`, so
each resolves against the Kubernetes namespace `sysops-d` and its Service/Deployment names.
Validation is a separate, non-idempotent step: point the agent at an ADL and let it judge
the system as it stands.

## `actual/` - the architecture of the running system

Three files. The first two are one per coupling plane from *Software Architecture: The Hard
Parts*; the third holds the one rule that spans both databases:

- **[`sysops-static-quantum.adl`](actual/sysops-static-quantum.adl)** - STATIC coupling.
  Declares the `SysopsNS` namespace, three architectural **quanta** (Customer, Ticketing,
  Notification), which database and services sit `WITHIN` each quantum, and the
  data-ownership assertions. Static coupling is what
  defines a quantum: things bound together at rest (a shared database, direct contracts)
  belong to the same independently deployable unit.

- **[`sysops-dynamic-quantum.adl`](actual/sysops-dynamic-quantum.adl)** - DYNAMIC coupling.
  The **Ticket Assignment Saga** on the three Hard Parts axes: Communication (both
  cross-quantum hops asynchronous), Coordination (`Choreography` - services react to broker
  events, no orchestrator), Consistency (`Eventual` - the databases converge once the broker
  drains). It asserts the declared communication holds AND that no synchronous communication
  crosses a quantum boundary.

- **[`sysops-data-consistency.adl`](actual/sysops-data-consistency.adl)** - CROSS-DATABASE
  consistency. One `ASSERT`: once the message broker is drained, the Customer Database and
  the Ticketing Database hold the same set of ticket keys. This is the saga's `Eventual`
  consistency made checkable. No single-database constraint can express it, so it lives in
  its own file and the consistency fitness function reads it.

Async + Eventual + Choreography is the **Anthology Saga**, the most decoupled pattern in the
taxonomy. The running system realizes it as two broker channels on the `sysops.events`
exchange: `ticket.created` (Ticket Creation -> Assignment) and `expert.assigned`
(Assignment -> Notification).

Fitness tools: `get_service_db_config` + `get_db_connections` for the static plane;
`get_communication_edges` for the saga; `get_queue_depth` + `get_ticket_key_hash` +
`get_ticket_key_diff` for cross-database consistency.

## `responsiveness/` - quality attributes at escalating scope

Each file declares one or more `DEFINE CAPABILITY` with a percentile threshold and an
`ASSERT` that the capability holds. They walk the SAME characteristic (responsiveness) across
different scopes, plus a scalability capability - a compact demonstration that a fitness
function is only as precise as the scope its ADL names.

| File | Scope | Capability |
|---|---|---|
| [`sysops-resp.adl`](responsiveness/sysops-resp.adl) | whole system (`SysopsNS.sysops-d`) | p95 < 15ms |
| [`sysops-domain-resp.adl`](responsiveness/sysops-domain-resp.adl) | a domain (`SysopsNS.Customer`) | p95 < 15ms |
| [`sysops-service-resp.adl`](responsiveness/sysops-service-resp.adl) | a service (Ticket Creation) | p95 < 15ms |
| [`sysops-api-resp.adl`](responsiveness/sysops-api-resp.adl) | two API endpoints (`post` / `get /api/ticket`) | p95 < 10ms each |
| [`sysops-scalability-resp.adl`](responsiveness/sysops-scalability-resp.adl) | Ticket Creation Service | responsiveness p95 < 15ms AND scalability max 5000 concurrent users |

Fitness tools: `get_service_latency` (per-service p50/p95/p99 from the Prometheus histogram)
plus `find_traces` / `get_trace_spans` (Tempo) for per-hop timing. A scalability capability
needs a load ramp across increasing concurrency, not a single measurement.

## `coupling/` - pass, fail, and a quantum trap

The teaching set: same running system, different specifications, so a verdict isolates to one
plane.

- **[`saga-pass.adl`](coupling/saga-pass.adl)** - both saga hops asynchronous; matches the
  observed broker channels, so the communication and no-sync-between-quanta assertions hold.
- **[`saga-fail.adl`](coupling/saga-fail.adl)** - identical except it declares
  `Ticket Creation -> Assignment` **synchronous**. The running system runs that hop
  asynchronously, so the declaration contradicts reality and the assertion fails. In quantum
  terms, a synchronous hop across the boundary would also fuse two quanta into one.
- **[`sysops-static-quantum.adl`](coupling/sysops-static-quantum.adl)** - declares
  Notification as its own quantum. The subtle trap: the two data-ownership assertions pass,
  yet `notification-service` shares `ticketing-db` with the Ticketing Quantum, which
  statically binds it in, so the declared Notification Quantum is not realized. Asynchronous
  messaging is necessary but not sufficient for a separate quantum; a shared transactional
  database overrides it.
- **[`sysops-contracts.adl`](coupling/sysops-contracts.adl)** - the Contract Abstraction
  capability of each channel a quantum publishes (`unversioned-event` for the two broker
  events, `shared-database` for `ticketing-db`). Read together with
  `actual/sysops-static-quantum.adl` to compute the pain distance of each quantum, the
  Zone-of-Pain half of the book's NDQMS metric. A channel's contract abstraction cannot be
  observed from a running cluster, so it is declared here and the fitness function holds the
  system to the claim.

## `orchestration/` - the orchestrated alternative

The same Ticket Assignment Saga redesigned around a central mediator, for contrast with the
choreographed `actual/` design. Not deployed.

- **[`saga-orch-pass.adl`](orchestration/saga-orch-pass.adl)** - Coordination
  `Orchestration`: a `Creation Orchestrator` synchronously drives Ticket Creation, then
  dispatches Assignment and Notification asynchronously. Its assertion is the structural
  signature of orchestration: all communication is hub-and-spoke between the orchestrator and
  the other services, with no direct service-to-service edges.
- **[`sysops-static-coupling-orch.adl`](orchestration/sysops-static-coupling-orch.adl)** -
  the static coupling for that variant, adding `creation-orchestrator` to the Customer domain
  while keeping data ownership decentralized.

## `archive/`

The earlier, pre-quantum ADLs (`saga-pass.adl`, `saga-fail.adl`, `sysops-static-coupling.adl`)
that described the system with domains rather than explicit quanta. Superseded by `actual/`
and `coupling/`; kept for reference.

## The agent IS the fitness function

An AI agent reads an ADL, observes the running system with the read-only MCP tools, and
judges. No bespoke checker is written per rule. The tools, by plane:

| Plane / characteristic | MCP tools |
|---|---|
| Static coupling / quanta / data ownership | `get_service_db_config`, `get_db_connections` |
| Dynamic coupling / the saga | `get_communication_edges`, `get_queue_depth`, `get_ticket_key_hash` |
| Responsiveness / scalability | `get_service_latency`, `find_traces`, `get_trace_spans` |

See [`../mcp-tools/README.md`](../mcp-tools/README.md) for the tools and how to run them.
