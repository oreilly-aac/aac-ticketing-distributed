# sysops-fitness: the fitness-function MCP server

`sysops_mcp_server.py` gives an AI agent (Claude Code is the reference driver) eyes on the
RUNNING Sysops Squad D. The agent is the fitness function: it reads an ADL, calls these tools to
observe reality, and judges whether reality honours the architecture. The tools return raw
observed facts and make no judgement of their own; nothing here mutates the system.

The server is standard library only (nothing to `pip install`, Python 3.9+), speaks MCP
(JSON-RPC 2.0 over stdio) directly, and observes the cluster with `kubectl` (`get`, and `exec`
into pods to run `psql` and RabbitMQ's admin CLI and management API), the runtime-flow backend
(the `hubble` CLI, or Istio telemetry read from Prometheus over `urllib`), and the Tempo query
API over `urllib`. It is read-only.

## Registering the server with Claude Code

From the repository root, under the exact name `sysops-fitness` (the book and every
`--allowedTools` list below address the tools as `mcp__sysops-fitness__<tool>`):

```bash
claude mcp add sysops-fitness -- python3 "$PWD/mcp-tools/sysops_mcp_server.py"
claude mcp list
```

The server reads its configuration from the environment. Pass values through `claude mcp add`
with `-e`, or export them before starting Claude Code:

| Variable | Default | Meaning |
|---|---|---|
| `KUBE_CONTEXT` | current context | kubectl context to observe |
| `NAMESPACE` | `sysops-d` | namespace the app runs in |
| `BROKER_DEPLOYMENT` | `rabbitmq` | the broker's Deployment (container `BROKER_CONTAINER`, default `rabbitmq`) |
| `FLOW_SOURCE` | `istio` | runtime-flow backend: `istio` (Prometheus) or `hubble` (Cilium) |
| `HUBBLE_SERVER` | `localhost:4245` | hubble relay address when `FLOW_SOURCE=hubble` |
| `PROM_URL` | `http://localhost:9090` | Prometheus base URL (port-forward it, see below) |
| `TEMPO_URL` | `http://localhost:3200` | Tempo query API base URL (port-forward it, see below) |
| `METRIC_NAME` | `http_server_requests_seconds` | latency histogram both languages emit |
| `SERVICE_LABEL` | `service` | metric label the PodMonitors stamp with the service name |
| `LATENCY_WINDOW` | `5m` | the PromQL range used by every `rate()` in the file (see below) |
| `TRACE_LOOKBACK` | `3600` | seconds of history Tempo searches cover |

`LATENCY_WINDOW` is the only tuning knob most readers touch. No PromQL range is a literal
anywhere in the file; every `rate()` reads this variable, every payload reports the window it
used, and a malformed value (anything but digits followed by `s`, `m`, `h` or `d`) is rejected
with a clear error instead of being pasted into a query. The tuning rule: a Prometheus `rate()`
needs at least four samples in its range, so the window must be at least four times the scrape
interval, which the chart sets to `15s` by default and exposes as
`global.observability.scrapeInterval`. `1m` is therefore the practical floor, and it is the
right setting for a short demo run on kind or minikube, where the traffic you generate by hand
is minutes old at most; below it the percentiles go empty or NaN, which reads like a broken
tool. A shorter window costs Prometheus nothing (it evaluates fewer samples, not more), so the
trade is freshness against having enough samples to be meaningful, never speed.

Prometheus and Tempo are reached over port-forwards in a second terminal (adjust the namespace
and Service names to your observability install):

```bash
kubectl -n observability port-forward svc/kube-prometheus-stack-prometheus 9090:9090 &
kubectl -n observability port-forward svc/tempo 3200:3200 &
```

## The tools (nine)

| Tool | ADL concern | What it observes |
|---|---|---|
| `get_service_db_config` | data ownership | the database each service is CONFIGURED to reach, from its Deployment's uniform `DB_URL`, resolved to a bare host; one `service -> database` line per service |
| `get_db_connections` | data ownership | the service-to-database connections actually OBSERVED at runtime: Hubble flows with `FORWARDED`/`DROPPED` verdicts, or Istio `istio_tcp_connections_opened_total` via Prometheus, which is cumulative since the sidecars started and says so |
| `get_queue_depth` | consistency | messages still in the broker queues; `0` means quiescent |
| `get_ticket_key_hash(domain)` | consistency | md5 of the SET of ticket keys in `customer` or `ticketing`; equal when the broker is drained |
| `get_ticket_key_diff` | consistency | the ticket keys present in one domain but not the other, both directions, capped lists plus totals |
| `get_communication_edges` | communication style | async hops as broker channels (queue, consumers, publishers, and publisher -> consumer pairs from traces), sync hops as direct service-to-service flows; a blind view is a `BLIND:` warning, never an empty list |
| `get_service_latency(service)` | responsiveness | p50/p95/p99 and request rate over `LATENCY_WINDOW`, so "fast" can be told from "no traffic" |
| `find_traces(service, span_name?)` | responsiveness, tracing | recent traces from Tempo (id, root service/span, duration), newest first, plus the service names Tempo knows |
| `get_trace_spans(trace_id)` | responsiveness, tracing | every span, ordered, with the cross-service hops paired producer -> consumer and their gap |

## The fitness functions, one `claude -p` command each

Each command ends in one line, `VERDICT: PASS` or `VERDICT: FAIL`. Run them from the
repository root with the server registered and, for entries 3 and 6 to 8, Prometheus and Tempo
port-forwarded. The ADL files they `Read` live under `adl/` in this repository and are
hand-maintained; the prompt says how to observe, the ADL states the rule.

### 1. Data ownership

Static coupling: the two `ASSERT`s in `adl/actual/sysops-static-quantum.adl` say each domain's
database is accessed only by that domain's services. Configuration is the evidence; runtime
connections are the corroboration.

```bash
claude -p 'Read adl/actual/sysops-static-quantum.adl. It defines two domains, each with its
services, and two databases, and its two ASSERTs say each database is only accessed by the services
of its own domain. Call mcp__sysops-fitness__get_service_db_config to learn which database
every service is configured to reach, and mcp__sysops-fitness__get_db_connections to see which
connections were observed at runtime (note that on Istio the counter is cumulative since the
sidecars started). For every service, state its domain, the database it reaches, and whether
that honours the ASSERTs. If any service reaches the database of the other domain, name the
service, the database, and the ASSERT it breaks. Finish with one line: VERDICT: PASS or
VERDICT: FAIL.' --allowedTools "Read,mcp__sysops-fitness__get_service_db_config,mcp__sysops-fitness__get_db_connections"
```

Expected on the healthy system: `VERDICT: PASS`.

**The BAD seed.** Point a Ticketing service at the Customer database, then rerun the command:

```bash
kubectl -n sysops-d set env deploy/assignment-service DB_URL=postgresql://customer-db:5432/customer
```

`get_service_db_config` now reports `assignment-service -> customer-db`, and the fitness
function answers `VERDICT: FAIL`, naming `assignment-service`, `customer-db`, and the ASSERT
`Customer Database is only accessed by Customer Domain Services`. The seeded pod also fails
readiness: `customer-db` serves database `customer` as role `customer` with its own password,
so a service carrying the Ticketing credentials cannot log in. Revert with the same command and
the Ticketing value:

```bash
kubectl -n sysops-d set env deploy/assignment-service DB_URL=postgresql://ticketing-db:5432/ticketing
```

After the revert, `get_service_db_config` is clean again while `get_db_connections` on Istio
still shows `assignment-service -> customer-db`: `istio_tcp_connections_opened_total` is
cumulative since the sidecars started, and the crossing stays in the runtime view until the
pod is replaced. The tool says so in its `note`.

### 2. Cross-database consistency

`adl/actual/sysops-data-consistency.adl` states one ASSERT: once the broker is drained, the two
databases hold the same set of ticket keys.

```bash
claude -p 'Read adl/actual/sysops-data-consistency.adl. Call
mcp__sysops-fitness__get_queue_depth; if any messages are still queued the system is not
quiescent, say so and stop with VERDICT: FAIL. Otherwise call
mcp__sysops-fitness__get_ticket_key_hash with domain customer and again with domain ticketing
and compare the two hashes and counts. If they differ, call
mcp__sysops-fitness__get_ticket_key_diff and name every ticket key that is present in one
domain but not the other, in both directions. Finish with one line: VERDICT: PASS or VERDICT:
FAIL.' --allowedTools "Read,mcp__sysops-fitness__get_queue_depth,mcp__sysops-fitness__get_ticket_key_hash,mcp__sysops-fitness__get_ticket_key_diff"
```

To watch it go red, seed a row into the Customer domain's ticket table by hand (the book does
exactly this), then rerun:

```bash
kubectl -n sysops-d exec deploy/customer-db -c postgres -- psql -U customer -d customer -c \
  "INSERT INTO tickets (ticket_key, customer_id, description, location, status) VALUES ('deadbeef', 'nobody', 'seeded by hand', 'Austin, TX', 'CREATED')"
```

The diff names `deadbeef` as present only in `customer`. Delete the row to recover.

### 3. Communication style

`adl/actual/sysops-dynamic-quantum.adl` declares the saga as the system actually behaves: both
hops asynchronous, choreographed, eventually consistent, and asserts no synchronous
communication between quanta. Needs the mesh (or Hubble) and Prometheus, because the
synchronous half of the answer comes from runtime flows.

```bash
claude -p 'Read adl/actual/sysops-dynamic-quantum.adl. Call
mcp__sysops-fitness__get_communication_edges. For each DEFINE COMMUNICATION, find the
matching observed hop: an asynchronous declaration is honoured by a broker channel whose
publisher and consumer are the two services named; a synchronous declaration is honoured by
a direct service-to-service flow. Then check the ASSERT that forbids synchronous
communication between quanta against the observed service-to-service edges (edges from the
two UIs are browser traffic, not inter-quantum calls). If the result carries a warning
beginning BLIND:, the synchronous view was not observed at all; you cannot certify the
boundary, say so, and answer FAIL. Finish with one line: VERDICT: PASS or VERDICT: FAIL.' --allowedTools "Read,mcp__sysops-fitness__get_communication_edges"
```

Expected: `VERDICT: PASS`. The teaching contrast uses the two variants under `adl/coupling/`:
`adl/coupling/saga-pass.adl` is the passing variant, and `adl/coupling/saga-fail.adl`
declares Ticket Creation -> Assignment as synchronous while the running system carries it over
the broker. Rerun the command with `Read adl/coupling/saga-fail.adl` in place of the actual
ADL and it answers `VERDICT: FAIL`, because the declared synchronous hop is nowhere in the
observed service-to-service edges while the broker channel `ticket.created` is.

### 4. Quantum placement

The same file, `adl/actual/sysops-static-quantum.adl`, is read by a second, different fitness
function. Entry 1 asks whether each service reaches its own DOMAIN's database, which is what the
two ASSERTs state. This one asks whether each QUANTUM's database is touched only by services
placed `WITHIN` that quantum, which no ASSERT states.

```bash
claude -p 'Read adl/actual/sysops-static-quantum.adl and list its quanta, which database is
defined WITHIN each quantum, and which services are placed WITHIN each quantum. Call
mcp__sysops-fitness__get_service_db_config. For every quantum that owns a database, list the
services that reach it and say whether each of them is placed WITHIN that quantum. Name every
service that reaches a database outside its own quantum. Then judge against the ASSERTs the
ADL actually states, and only those: is any stated ASSERT violated? Say explicitly whether the
quantum-placement rule you just checked is asserted anywhere in the file. Finish with one line:
VERDICT: PASS or VERDICT: FAIL.' --allowedTools "Read,mcp__sysops-fitness__get_service_db_config"
```

Expected: `VERDICT: PASS`, and that is the point. A quantum boundary IS crossed on this system:
`notification-service` sits `WITHIN Notification Quantum` and reaches `ticketing-db`, which is
defined `WITHIN Ticketing Quantum`. The fitness function still passes because the `WITHIN`
clauses are placement declarations that nothing makes enforceable; the file asserts data
ownership per DOMAIN, never per QUANTUM. A fitness function that passes because the rule was
never written is the most useful thing this ADL demonstrates: the agent names the crossing in
its report and then, honestly, passes the only rules it was given. Write the ASSERT and it
goes red.

### 5. Pain distance (the Zone-of-Pain half of NDQMS)

Reads the quanta from `adl/actual/sysops-static-quantum.adl` and each channel's Contract
Abstraction from `adl/coupling/sysops-contracts.adl`, observes the edges, and computes per
quantum where it sits relative to the main sequence. This one expects `VERDICT: FAIL`,
because Ticketing publishes its own database as a channel.

```bash
claude -p 'Read adl/actual/sysops-static-quantum.adl for the quanta and the services placed
WITHIN each, and adl/coupling/sysops-contracts.adl for each channel and its Contract
Abstraction. Call mcp__sysops-fitness__get_communication_edges and
mcp__sysops-fitness__get_service_db_config. Build the edge list with this direction, and
state it before computing anything: edges run consumer -> provider. For an asynchronous event
the SUBSCRIBER is the consumer and the PUBLISHER is the provider, so ticket.created is an
edge from the Assignment service (Ticketing quantum) to the Ticket Creation service (Customer
quantum), and expert.assigned an edge from Notification to Assignment. For a shared database,
the service that reaches into it is the consumer and the quantum that owns the database is the
provider, so notification-service reaching ticketing-db is an edge from the Notification
quantum to the Ticketing quantum over the channel ticketing-db. Use severity weights: async
event 0.4, sync call 0.6, shared database 1.0; traffic 1.0 for every edge; abstraction a(c):
unversioned-event 0.5, shared-database 0.0; consumption weight u(c) = the SUM of the weights
of the edges through channel c. For each quantum compute W_out = sum of weights of edges it is
the consumer of, W_in = sum of weights of edges it provides, QI = W_out / (W_out + W_in), QCA =
sum(a(c) * u(c)) / sum(u(c)) over the channels it publishes (0 when it publishes none), S = QCA
+ QI - 1, DP = max(0, -S). Show the arithmetic per quantum. Any quantum with DP > 0 is in the
Zone of Pain; name the deepest one and why. Finish with one line: VERDICT: PASS if every DP is
0, otherwise VERDICT: FAIL.' --allowedTools "Read,mcp__sysops-fitness__get_communication_edges,mcp__sysops-fitness__get_service_db_config"
```

Expected result: Customer DP 0.50, Ticketing DP 0.63, Notification DP 0.00, and
`VERDICT: FAIL` with Ticketing deepest in the Zone of Pain because it publishes its own
database as a channel (`notification-service` reaches `ticketing-db`, a shared-database channel
with abstraction 0.0 and severity 1.0).

### 6. Responsiveness

`adl/responsiveness/sysops-resp.adl` declares the system-wide responsiveness CAPABILITY,
`p95 < 15ms`. The running system is held to that threshold, nothing else. The command runs at
the server default `LATENCY_WINDOW` (5m); `LATENCY_WINDOW=1m` is an option worth knowing
about, because at one minute the tickets a reader filed before typing the command have usually
slid out of the window, and a fresh `scripts/walk-ticket-lifecycle.sh` right before the
command is the easy fix either way. Needs Prometheus and Tempo.

```bash
claude -p 'Read adl/responsiveness/sysops-resp.adl and state the threshold it declares. Call
mcp__sysops-fitness__get_service_latency for each of registration-service, profile-service,
ticket-creation-service, assignment-service, notification-service and
ticket-completion-service. Report the p50, p95 and p99 of each service in ms, its request rate,
and the window the tool used; a service with no traffic in the window has no evidence and
must be reported as such, not as fast. Then call mcp__sysops-fitness__find_traces for
ticket-creation-service with span_name "POST /tickets", take the newest trace, call
mcp__sysops-fitness__get_trace_spans on it, and report the span count, the end-to-end
duration, and the two per-hop gaps (ticket-creation -> assignment and assignment ->
notification), so the reader sees whether the time is inside the services or between them.
Judge the p95 of every service that had traffic against the declared threshold. Finish with
one line: VERDICT: PASS or VERDICT: FAIL.' --allowedTools "Read,mcp__sysops-fitness__get_service_latency,mcp__sysops-fitness__find_traces,mcp__sysops-fitness__get_trace_spans"
```

### 7. Scalability

`adl/responsiveness/sysops-scalability-resp.adl` declares the per-service responsiveness
CAPABILITIES and a `max 5000 concurrent users` scalability CAPABILITY. Same default window,
same `LATENCY_WINDOW=1m` option. Needs Prometheus.

```bash
claude -p 'Read adl/responsiveness/sysops-scalability-resp.adl and list every CAPABILITY it
declares with its number. Call mcp__sysops-fitness__get_service_latency for each of
registration-service, profile-service, ticket-creation-service, assignment-service,
notification-service and ticket-completion-service. For each per-service responsiveness
capability, compare the observed p95 to the declared threshold and report the request rate
the percentile was measured under. For the concurrent-users capability, state the load the
observation actually represents (the summed request rate over the window) and be explicit
that a demo walk is not a load test: the capability is honoured only if the observed
percentiles hold at a load that stands in for the declared one, and if the observed load is
nowhere near it the capability is unverified. Finish with one line: VERDICT: PASS or VERDICT:
FAIL, where unverified counts as FAIL.' --allowedTools "Read,mcp__sysops-fitness__get_service_latency"
```

### 8. End-to-end tracing across the broker

One created ticket must be ONE trace spanning `ticket-creation (Python) -> ticket.created ->
assignment (Java) -> expert.assigned -> notification (Java)`, not three disconnected traces.
Needs Tempo. Walk a ticket first so there is something to find.

```bash
claude -p 'Call mcp__sysops-fitness__find_traces for ticket-creation-service with span_name
"POST /tickets" and pick the newest trace. Call mcp__sysops-fitness__get_trace_spans on it.
Confirm that this ONE trace holds spans from all three of ticket-creation-service,
assignment-service and notification-service, list the spans in order with their service and
offset, and report the per-hop gaps for ticket.created and expert.assigned. Also check that
the service names Tempo knows include all six services. If any of the three services is
missing from the trace, the propagation across the broker is broken at that hop; name it.
Finish with one line: VERDICT: PASS or VERDICT: FAIL.' --allowedTools "mcp__sysops-fitness__find_traces,mcp__sysops-fitness__get_trace_spans"
```

## Which layers each fitness function needs

| Entry | kubectl | Broker | Mesh or Hubble + Prometheus | Tempo |
|---|---|---|---|---|
| 1 data ownership | yes | no | optional (runtime corroboration) | no |
| 2 cross-database consistency | yes | yes (queue depth) | no | no |
| 3 communication style | yes | yes | yes | optional (publisher -> consumer pairs) |
| 4 quantum placement | yes | no | no | no |
| 5 pain distance | yes | yes | yes | optional |
| 6 responsiveness | no | no | Prometheus | yes |
| 7 scalability | no | no | Prometheus | no |
| 8 end-to-end tracing | no | no | no | yes |

## CLI mode

Every tool can be exercised without an agent:

```bash
python3 mcp-tools/sysops_mcp_server.py list
python3 mcp-tools/sysops_mcp_server.py call get_service_db_config
python3 mcp-tools/sysops_mcp_server.py call get_queue_depth
python3 mcp-tools/sysops_mcp_server.py call get_ticket_key_hash domain=customer
python3 mcp-tools/sysops_mcp_server.py call get_ticket_key_diff
python3 mcp-tools/sysops_mcp_server.py call get_communication_edges
PROM_URL=http://localhost:9090 python3 mcp-tools/sysops_mcp_server.py call get_service_latency service=assignment-service
TEMPO_URL=http://localhost:3200 python3 mcp-tools/sysops_mcp_server.py call find_traces service=ticket-creation-service span_name='POST /tickets'
TEMPO_URL=http://localhost:3200 python3 mcp-tools/sysops_mcp_server.py call get_trace_spans trace_id=<id>
```

Arguments are `key=value` pairs or one JSON object (`'{"domain": "ticketing"}'`).

## Offline tests

The pure parsers, the parts that silently drift, are covered without a cluster:

```bash
python3 mcp-tools/test_flows.py
```

They cover the reducer from a Hubble flow payload to a normalized edge list, the reducer from an
Istio/Prometheus payload to the same shape, the `DB_URL` resolver for both the
`jdbc:postgresql://host/...` and the `postgresql://user:pass@host/...` shapes, the
`LATENCY_WINDOW` validation, and the per-hop pairing of trace spans.
