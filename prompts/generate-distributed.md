# Generate Sysops Squad D (polyglot, ADL-guided)

> This prompt generates "Sysops Squad D", a distributed trouble-ticket system: six
> independently deployable services across two business domains, each domain with its
> own PostgreSQL database, deployed to Kubernetes with Istio. The Architecture
> Definition Language (ADL) below is the specification - build a system that satisfies
> every `DEFINE` and `ASSERT` in it.
>
> The prompt is the product: submit it to a fresh AI code-generation session in an
> empty working directory, with no project instruction files and no prior context.

## The ADL (build a system that satisfies these two ADLs)

```
DESCRIPTION Define Service and Database Relationships
NAMESPACE SysopsNS
DEFINE SYSTEM Sysops Squad D AS sysops-d
   DEFINE QUANTUM Customer Quantum
   DEFINE QUANTUM Ticketing Quantum
   DEFINE QUANTUM Notification Quantum

  DEFINE DATABASE Customer Database AS customer-db WITHIN Customer Quantum
  DEFINE DATABASE Ticketing Database AS ticketing-db WITHIN Ticketing Quantum

  DEFINE DOMAIN Customer AS customer
    USING LANGUAGE Python
    DEFINE SERVICE Registration AS registration-service WITHIN Customer Quantum
    DEFINE SERVICE Profile AS profile-service WITHIN Customer Quantum
    DEFINE SERVICE Ticket Creation AS ticket-creation-service WITHIN Customer Quantum

  DEFINE DOMAIN Ticketing AS ticketing
    USING LANGUAGE Java
    DEFINE SERVICE Assignment AS assignment-service WITHIN Ticketing Quantum
    DEFINE SERVICE Notification AS notification-service WITHIN Notification Quantum
    DEFINE SERVICE Ticket Completion AS ticket-completion-service WITHIN Ticketing Quantum

ASSERT(Customer Database is only accessed by Customer Domain Services)
ASSERT(Ticketing Database is only accessed by Ticketing Domain Services)
```

```
DEFINE SAGA Ticket Assignment Saga AS
    DEFINE COMMUNICATION SysopsNS.Ticket Creation TO SysopsNS.Assignment AS asynchronous
    DEFINE COMMUNICATION SysopsNS.Assignment TO SysopsNS.Notification AS asynchronous
    DEFINE COORDINATION Choreography
    DEFINE CONSISTENCY Eventual
    
ASSERT(Communication between services adheres to the defined communication declarations)
ASSERT(No synchronous communication between quanta)
```

## Your task

Build a working, deployable Sysops Squad D that satisfies the ADL above. Design the
internals however you see fit, but honor every `DEFINE` and `ASSERT`: the service list,
the domain/database ownership, the per-domain language, and the communication style.

Punctuation in every file you write is ASCII. Never emit an em dash (U+2014) or an en dash
(U+2013), in Markdown, code comments, string literals, or filenames; filenames are letters,
digits, space, hyphen, underscore and period only. Use a plain `-`, or rephrase with a comma,
a colon, parentheses, or two sentences. Watch Markdown table cells in particular: a
`|`-delimited row makes a dash feel like the natural separator between a link and the command
that follows it, and that is where an em dash tends to creep in. Write `, then` or a second
sentence there instead.

Spelling in every file you write is US English: honor, honored, behavior, color, organize,
license, center. This includes the `claude -p` prompts in the README, because the agent
echoes their wording into its verdicts and the book prints those verdicts.

## Mandatory technology stack

- A single **polyglot mono-repo**. The two toolchains live side by side:
  - **Ticketing domain (Java):** a Maven **multi-module** build, one module per
    Java service. Include the Maven Wrapper (`mvnw`, `mvnw.cmd`, `.mvn/wrapper/`) so
    it builds with only a JDK; local commands use `./mvnw`. Java (current LTS),
    Spring Boot per service.
  - **Customer domain (Python):** three Python services, each its own package with
    a modern Python toolchain (`pyproject.toml`; use `uv`, Poetry, or pip). A modern
    web framework (for example FastAPI), a PostgreSQL driver, and a client for the
    message broker below.
- **Pin a recent LTS release of every language runtime** (Java LTS, Node LTS, and so
  on; for a runtime with no LTS track, such as Python, a current stable release),
  chosen at generation time and written into the Dockerfiles. LTS base images are
  stable and widely mirrored, which keeps `docker build` reproducible for the most
  readers. For libraries and plugins, use the latest GA release compatible with the
  pinned runtime. Verify versions at generation time; do NOT pin from memory.
- **PostgreSQL, two domain databases:** `customer-db` and `ticketing-db`.
- **A message broker** for the asynchronous hops. Pick one mainstream broker with
  mature Python AND Java clients (for example RabbitMQ, Apache Kafka, or NATS) and
  deploy it with the app. The broker is **shared infrastructure, not a domain
  database** - it carries messages between domains but never becomes a back door
  into another domain's database, so the data-ownership assertions still hold.
  Keep the broker's Kubernetes probes CHEAP: a `tcpSocket` probe on the AMQP port,
  never an exec probe that shells out to the broker's own diagnostics CLI. This is a
  demo queue, not a production deployment. A diagnostics CLI has to start a second
  runtime just to answer, which routinely exceeds the 1-second default probe timeout,
  so the liveness probe restarts a broker that was healthy the whole time. Whenever an
  exec probe IS genuinely the only option anywhere in this system, set an explicit
  `timeoutSeconds` well above the command's real cost; never rely on the 1-second
  default.
- Two React single-page apps: a **customer web UI** and a separate **"iPhone" SPA**
  (view a ticket, complete a ticket). Dark-mode default, clean and simple, three
  clearly labeled areas in the customer UI (Customers, Tickets, Experts).
- **A multi-stage Dockerfile per service that builds entirely inside the container:** a
  builder stage on the language's LTS base image compiles and packages, then a slim
  runtime image gets only the artifact. So `docker build` alone produces a runnable
  image, and a reader needs only Docker to build (plus `kubectl`/`helm` to deploy),
  never a JDK, Python, Maven, `uv`, or Node on their machine. This container-only build
  is the reproducible path we optimize for.
- Deployable to any generic Kubernetes cluster via a **Helm umbrella chart** (a
  subchart per service, plus the two PostgreSQL instances, the message broker, and
  the SPAs). Portable: image registry/repository/tag are Helm values, no dependency
  on any CI system, GitOps controller, or private registry; plain image tag, no
  SemVer. The DEFAULT image name must be a neutral, registry-less local tag such as
  `local/<service>:latest`, built locally and loaded into the cluster (`kind load
  docker-image` / `minikube image load`) under an `IfNotPresent` pull policy, so the
  out-of-the-box build needs no registry account and pulls nothing. EVERY local
  Kubernetes distribution needs an explicit load step, so do NOT document any of them
  as needing none. Specifically, do NOT claim that Docker Desktop's Kubernetes shares
  the Docker daemon and therefore needs no load: it runs its own containerd, and under
  `IfNotPresent` it keeps serving whatever stale image already carries that tag, so a
  reader who trusts that claim ends up debugging a crash loop against a months-old
  binary. For Docker Desktop, document pushing to a local registry under a FRESH tag
  per build, and prefer a changing tag over `:latest` anywhere a rebuild must actually
  take effect. Do NOT bake any
  specific registry into the default (no `ghcr.io`, Docker Hub org, or private
  namespace); the registry stays a Helm-value override for pushing and pulling. Each
  service's deployment wires
  its domain database and (where it uses the broker) the broker connection through
  Helm values, so `helm install` alone brings up a working system - never rely on
  post-install `kubectl` patching for config.
- **Istio-ready:** the services run under the mesh (sidecar injection); the app
  builds, deploys, and runs correctly whether or not Istio and a
  Prometheus/Grafana/Tempo stack are present (observability is wired, not required).
- Instrumented for observability in BOTH languages per the "Observability contract"
  section below: a `http_server_requests_seconds` latency histogram + a PodMonitor per
  service, and OpenTelemetry traces that propagate across the broker so a whole ticket
  lifecycle is one end-to-end trace.
- Do NOT assume an Ingress controller or the Gateway API; expose UIs and APIs via
  ClusterIP Services reached with `kubectl port-forward`.
- Serve each SPA behind **its own reverse proxy** (the SPA's own static-file server,
  e.g. nginx) that forwards the SPA's API calls to the domain services **same-origin**:
  the browser calls a path on the page's own origin (for example `/svc/<service>/...`)
  and the proxy passes it to that service over cluster DNS. Consequences the design MUST
  honor: the SPA makes **only same-origin calls** (so no CORS is needed anywhere), it
  hardcodes **no** service host:port (use same-origin relative paths, overridable at
  runtime), and reaching a UI needs a `kubectl port-forward` to **only that UI** - never
  one per backend service. Keep the proxy namespace-agnostic (resolve service names via
  the pod's own DNS search domain). This is still plain `port-forward`, no Ingress.
- Email delivery via a simple stub (log the message).

## Observability contract (polyglot)

Every service emits metrics and traces so that on a cluster with a Prometheus Operator
(kube-prometheus-stack) plus Grafana and Tempo, metrics accumulate, a dashboard populates,
and a whole ticket lifecycle is queryable as ONE end-to-end trace. None of it is required to
run: with the stack absent, metrics are still exposed and trace export no-ops.

Metrics (both languages, ONE metric name):

- Expose `/actuator/prometheus` on every service. Emit a request-latency histogram named
  `http_server_requests_seconds` in BOTH languages so a single query and dashboard cover the
  whole system: Java via Micrometer with
  `management.metrics.distribution.percentiles-histogram.http.server.requests=true`; Python
  (FastAPI) via a `prometheus_client` Histogram of the same name, labeled `method`, `uri`
  (the route template, not the raw path), and `status`, recorded in an HTTP middleware.
- Scrape with a **PodMonitor per application service** (the Prometheus Operator mechanism),
  each relabeling the pod's name onto a `service` metric label so every series is attributable
  to a named service. Exclude the databases, the broker, and the SPAs (no metrics endpoint).
  Do NOT put `prometheus.io/scrape` annotations on the pods on an Operator cluster (they cause
  a second, service-unlabeled scrape); offer them only as an alternative for a plain
  annotation-based Prometheus with no Operator.

Tracing (must be end to end ACROSS the broker):

- **Verify the observability property NAMESPACE against the framework version you actually
  pin, at generation time.** Configuration keys move between major versions, and Spring
  ignores an unknown property SILENTLY, so a stale key yields a service that starts clean,
  serves traffic, exports metrics, logs no error, and emits ZERO traces. This has already
  happened once: `management.otlp.tracing.endpoint` is the Spring Boot 3.x key, while on
  Spring Boot 4.x the key is `management.opentelemetry.tracing.export.otlp.endpoint`. Read
  the reference documentation for the version you pinned; do NOT carry property names or the
  starter/dependency set over from memory, and do NOT assume the 3.x names still apply. The
  same caution applies to the environment-variable form of the key.
- Export OTLP traces to the in-cluster Tempo directly. Java (Spring): set the OTLP tracing
  endpoint environment variable matching the pinned Spring Boot version, to the full
  `.../v1/traces` path. Python (OTel SDK): set
  `OTEL_EXPORTER_OTLP_ENDPOINT` to the base URL (the SDK appends `/v1/traces`) and
  `OTEL_SERVICE_NAME`. Sample at 1.0 by default; export degrades to a warning when Tempo is absent.
- Do NOT trace the actuator health/readiness/liveness/scrape endpoints in EITHER language - they
  are infrastructure probes hit constantly (Kubernetes probes plus the Prometheus scrape loop) and
  at full sampling swamp the shared trace store, burying real ticket traces. Java: an
  `ObservationPredicate` that rejects `/actuator` server requests (drops the span and the request
  metric). Python: pass `excluded_urls="actuator"` to the FastAPI instrumentation and skip
  `/actuator` in the latency middleware.
- A single ticket lifecycle MUST be ONE trace spanning `ticket-creation (Python) ->
  ticket.created -> assignment (Java) -> expert.assigned -> notification (Java)`. That requires
  trace-context propagation across each RabbitMQ hop: the **producer** injects the W3C
  `traceparent` into the message headers and the **consumer** continues the trace. Python:
  instrument the broker client (e.g. the pika instrumentation) and publish inside the request
  span. Java/Spring AMQP: enable listener AND template observation
  (`spring.rabbitmq.listener.simple.observation-enabled` and
  `spring.rabbitmq.template.observation-enabled`). **Gotcha:** a hand-built `new
  RabbitTemplate(...)` bean does NOT pick up the ObservationRegistry, so its publishes carry no
  context and the next service starts a new, disconnected trace - either rely on Boot's
  auto-configured template (define only a `MessageConverter` bean, not a `RabbitTemplate` bean)
  or otherwise ensure the custom template is observation-enabled with the registry wired.
  Publish from within the consumer's scope so the producer span is a child of the consumer
  span.

Dashboard, datasource, and the responsiveness tools:

- Ship an actual Grafana dashboard as a ConfigMap labeled `grafana_dashboard: "1"`, keyed on the
  `service` label, with per-service RED panels (rate, errors, p50/p95/p99) and a note that the
  BETWEEN-services (per-hop) latency is a trace property, read from Tempo.
- The Grafana -> Tempo datasource is a one-time CLUSTER resource (port 3200), not shipped per-app.
- The `mcp-tools` server exposes responsiveness tools - per-service latency percentiles from
  Prometheus and per-hop span timing from Tempo - so the agent can check an ADL responsiveness
  rule (e.g. the p95 of a named service or hop) the same way it checks the data-boundary rules.

## Domains, services, and data ownership (the physical architecture)

**Customer domain (Python) -> `customer-db`:**
- `registration-service` - register a customer (short UUID id, name, city/state,
  email); customers live in `customer-db`.
- `profile-service` - update and list customer profiles (`customer-db`).
- `ticket-creation-service` - create a ticket: write the customer's ticket record
  (id, customer id, description, location, status) to `customer-db`, then publish a
  "ticket created" message to the broker for the Ticketing domain (asynchronous
  handoff - no direct call, no foreign-DB access).

**Ticketing domain (Java) -> `ticketing-db`:**
- `assignment-service` - consumes "ticket created" messages, records the inbound
  work in `ticketing-db`, matches an available expert by location, writes the
  ticketing view of the ticket (assigned expert, status) to `ticketing-db`, sets the
  expert's status, and publishes an "expert assigned" message. Experts live in
  `ticketing-db`; on boot, seed a small POOL of AVAILABLE experts (about eight, across a
  couple of locations) **idempotently** - create each only if its id is absent, so the
  seed never duplicates an existing table and always repopulates a fresh or ephemeral one.
  Assignment consumes one expert per ticket (marking it ASSIGNED) until completion frees it,
  so a pool larger than one or two is what keeps the demo working without manual reseeding.
  The README must say what happens when the pool runs dry, because a reader who creates
  tickets without completing them will get there after eight: every further ticket is left
  UNASSIGNED and the assignment service logs that no expert was available. Give the two
  recoveries, completing the open tickets from the handset SPA, or reinstalling for a
  fresh pool.
- `notification-service` - consumes "expert assigned" messages, emails the customer
  that an expert was assigned, and routes the ticket to the expert's device (stub:
  email `wmrichards1@gmail.com`, Expert 1). Email is a logging stub.
- `ticket-completion-service` - complete a ticket: update the ticketing view in
  `ticketing-db` to COMPLETE and free the assigned expert (synchronous).

**Data ownership rule the design must honor:** every service accesses ONLY its own
domain's database. `customer-db` is accessed only by the three Customer services;
`ticketing-db` only by the three Ticketing services. Cross-domain interaction
happens through the message broker, never direct foreign-DB access.

**The data-ownership boundary MUST be machine-checkable, and the app and its fitness
tool MUST agree on how.** A static fitness function reads which database each service is configured
to reach and compares it to the two ASSERTs. So every service, Python and Java alike,
publishes its database in ONE uniform Deployment env var, `DB_URL` holding a
`postgresql://<host>:5432/<db>` URL, the same name on all six, and the fitness tool reads
that var for every service, resolving it to a bare host (stripping any `jdbc:` prefix or
`user:pass@` credentials). Do NOT expose the database only through a framework variable
(`SPRING_DATASOURCE_URL`, `DATABASE_URL`) a language-agnostic fitness function cannot find; if a
framework needs its own, set both to the same value. A fitness function that finds no services,
because the app never set the var it reads, is a defect, not a pass.

## Ticket data and cross-database consistency

A ticket is represented in BOTH domains: the Customer domain holds the customer's
view (created by `ticket-creation-service` in `customer-db`), and the Ticketing
domain holds the processing view (assignment, status, completion, in `ticketing-db`).
Use a stable, shared **ticket key** (a short UUID minted at creation) as the
correlation id carried on the broker messages and stored in both databases. When the
system is quiescent (broker drained, nothing pending in the Ticketing store), the set
of ticket keys in `customer-db` should equal the set in `ticketing-db`.

## The ticket lifecycle (must work end to end)

A ticket passes through seven stages between a customer registering and an expert
completing the work. Ship a script that walks all seven stages through the two SPA proxies
the way a browser would, named exactly `scripts/walk-ticket-lifecycle.sh`; the book prints that
path. In the README, the script's printed output, and any other text a reader sees, call
the whole thing **the ticket lifecycle** and the items below **stages**, never "workflows"
and never "smoke test". The book chapter that walks a reader through this system uses "the
ticket lifecycle", and a reader should meet one name for it, not two.


1. Register a customer / update profile (`registration-service`, `profile-service`).
2. Create a ticket (`ticket-creation-service`): store in `customer-db`, publish
   "ticket created" to the broker.
3. Assignment (`assignment-service`): consume the message, record it in
   `ticketing-db`, match an expert by location, store the ticketing view, set expert
   status, publish "expert assigned".
4. Notification (`notification-service`): consume "expert assigned", email the
   customer (stub).
5. Ticket routing (`notification-service`): email the expert's device (stub, Expert 1).
6. Expert status: set to assigned on assignment, back to available on completion.
7. Ticket completion (`ticket-completion-service`): mark COMPLETE, free the expert.

## User interfaces

- **Customer web UI** (React SPA): three labeled areas - Customers
  (register/update/list), Tickets (create/list-with-status), Experts (list with
  status). Dark-mode default.
- **iPhone SPA** (separate React app): view a ticket and complete a ticket.
- **Both SPAs ship a light theme as well.** Dark is the default because it demos well; the
  book's screenshots are printed and need light. Three ways to get light, all of which must
  work: a small toggle in each SPA's header that persists in `localStorage`; the query
  parameter `?theme=light` on any page, which wins over the stored choice for that load; and
  the Helm value `global.ui.theme` (`dark` or `light`, default `dark`), which the nginx
  container exposes to the page so a whole deployment can be installed light with
  `--set global.ui.theme=light`. The light theme is a real palette, not inverted colors:
  white or near-white surfaces, dark text, the same status colors readable on both. Every
  screen must render correctly in both themes, and the README documents all three switches
  in one short paragraph.

## The fitness-function MCP server (the agent IS the fitness function)

Generate a small MCP server at `mcp-tools/sysops_mcp_server.py` that gives an AI agent
(Claude Code is the reference driver) eyes on the RUNNING system, so the agent itself is
the fitness function: it reads an ADL, calls these tools to observe reality, and judges
whether reality honors the architecture. The tools return RAW observed facts and make no
judgment; the reasoning is the agent's.

The server:

- **Dependency-free**, standard library only. It speaks MCP (JSON-RPC 2.0 over stdio)
  directly, and observes the cluster with `kubectl` (`get`, and `exec` into pods to run
  `psql` and the broker's admin CLI), the runtime-flow backend (the `hubble` CLI or
  Prometheus over `urllib`), and the Tempo query API over `urllib`.
- **Read-only**: no tool mutates the system.
- **Configured via env with defaults, nothing cluster-specific hard-coded**:
  `KUBE_CONTEXT`, `NAMESPACE` (default `sysops-d`), the broker Deployment name,
  `FLOW_SOURCE` (`hubble` or `istio`), the Hubble relay address, `PROM_URL`, `TEMPO_URL`,
  the metric name and service label, and `LATENCY_WINDOW` (default `5m`), the PromQL
  range used by every `rate()` in the responsiveness tools. No PromQL range may be a
  literal anywhere in the file; every one of them reads this variable.
- **A CLI mode** for exercising a tool without an agent:
  `python3 sysops_mcp_server.py call <tool> [args]`.

The tools, by ADL concern:

- Data-ownership boundary (the two static-coupling ASSERTs):
  - `get_service_db_config` - the database each service is CONFIGURED to reach, read from
    its Deployment's uniform `DB_URL` env (the data-ownership contract above) and resolved
    to a bare host; returns one `service -> database` line per service.
  - `get_db_connections` - the service-to-database connections actually OBSERVED at
    runtime: Cilium/Hubble eBPF flows with the `FORWARDED`/`DROPPED` verdict when
    `FLOW_SOURCE=hubble`, or Istio TCP telemetry via Prometheus (no drop verdict) when
    `FLOW_SOURCE=istio`.
- Cross-database consistency:
  - `get_queue_depth` - messages still in the broker queues; `0` means quiescent.
  - `get_ticket_key_hash(domain)` - an md5 of the SET of ticket keys in a domain's
    database (`customer` or `ticketing`); when the broker is drained, the two are equal.
  - `get_ticket_key_diff` - the ticket keys present in one domain's database but not the
    other, both directions, as two explicit lists. A hash tells the agent THAT the domains
    diverged; only this tells it WHICH ticket diverged, and a fitness function that cannot
    name the offending row sends a human back to psql. Cap the returned lists and report a
    total count alongside them.
- Communication style (the saga's `DEFINE COMMUNICATION` declarations):
  - `get_communication_edges` - the inter-service hops observed at runtime: an async hop
    as a broker channel (a queue with a consumer), a sync hop as a direct
    service-to-service flow. **An empty result MUST be distinguished from a blind one.**
    If the flow query succeeds but the telemetry holds zero series for the namespace, the
    tool has not observed "no synchronous edges", it has observed nothing at all; say so in
    `warnings`. Silently returning an empty list lets an agent certify a boundary it never
    actually looked at, which is the worst failure a fitness function can have.
- Responsiveness (for ADL latency rules):
  - `get_service_latency(service)` - per-service latency percentiles (p50/p95/p99) from
    the Prometheus histogram, plus the request rate over the same window so an agent can
    tell "fast" from "no traffic". Every `rate()` here uses `LATENCY_WINDOW`, the returned
    payload reports the window it actually used, and any warning that names a time span
    quotes that same value rather than a hard-coded "5 minutes". Reject a malformed value
    (anything but digits followed by `s`, `m`, `h`, or `d`) with a clear error instead of
    pasting it into a query. Document the tuning rule where the variable is described:
    a Prometheus `rate()` needs at least four samples in its range, so the window must be
    at least four times the scrape interval, which the chart sets to `15s` by default and
    exposes as `global.observability.scrapeInterval`. `1m` is therefore the practical
    floor and is the right setting for a short demo run on kind or minikube, where the
    traffic you generate by hand is minutes old at most; below it the percentiles go
    empty or NaN, which reads like a broken tool. A shorter window costs Prometheus
    nothing - it evaluates fewer samples, not more - so the trade is freshness against
    having enough samples to be meaningful, never speed.
  - `find_traces(service)` - recent traces from Tempo (id, root service/span, duration).
  - `get_trace_spans(trace_id)` - every span in a trace, ordered, so the agent can compute
    a between-services (per-hop) latency.

Also generate:

- **Offline unit tests** (`mcp-tools/test_flows.py`, no cluster) for the pure parsers: the
  functions that reduce a Hubble flow payload and an Istio/Prometheus payload to a
  normalized edge list, and the function that resolves a `DB_URL` (both
  `jdbc:postgresql://host/...` and `postgresql://user:pass@host/...` shapes) to a bare
  host. These are the parts that silently drift, so they must be tested by the generation.
- **`mcp-tools/README.md`** documenting: registering the server with Claude Code from the
  repo root, the per-fitness-function `claude -p` command for each ADL concern (each ending in one
  line, `VERDICT: PASS` or `VERDICT: FAIL`), the BAD-seed that injects a data-ownership
  violation (point a Ticketing service's `DB_URL` at the customer database) and its revert,
  and the CLI mode. Eight entries, in exactly this order, because the book walks them in it
  and numbers them the same way: (1) data ownership, (2) cross-database consistency, (3)
  communication style, (4) quantum placement, (5) pain distance, (6) responsiveness, (7)
  scalability, (8) end-to-end tracing across the broker. The responsiveness entry (6) MUST,
  after the per-service percentiles, also call `find_traces` for `ticket-creation-service`
  with a `POST /tickets` root and `get_trace_spans` on the newest trace, and report the span
  count, the end-to-end duration, and the two per-hop gaps, so the reader sees in one verdict
  that the time is inside the services and not between them. Besides the six familiar ones,
  it MUST carry **end-to-end tracing across the broker**, a command that calls `find_traces` for
  `ticket-creation-service`, picks a `POST /tickets` root, calls `get_trace_spans`, confirms
  ONE trace holds spans from all three of ticket-creation, assignment and notification, and
  reports the per-hop gaps; and **pain distance**, the Zone-of-Pain half of NDQMS: a
  command that reads `adl/actual/sysops-static-quantum.adl` for the quanta and
  `adl/coupling/sysops-contracts.adl` for each channel's Contract Abstraction, calls
  `get_communication_edges` and `get_service_db_config`, and computes per quantum
  QI = W_out/(W_out+W_in), QCA = sum(a(c)*u(c))/sum(u(c)) over channels it publishes,
  where the command MUST state the edge direction or the agent inverts QI: edges run
  consumer -> provider, for an asynchronous event the SUBSCRIBER is the consumer and the
  PUBLISHER is the provider, and for a shared database the service that reaches into it is
  the consumer. State the expected result too: Customer DP 0.50, Ticketing DP 0.63,
  Notification DP 0.00, Ticketing deepest in the Zone of Pain because it publishes its own
  database as a channel;
  S = QCA + QI - 1, DP = max(0, -S), with severity async event 0.4, sync call 0.6, shared
  database 1.0, traffic 1.0 for every edge, abstraction unversioned-event 0.5 and
  shared-database 0.0, and consumption weight u(c) the SUM of the weights of the edges through
  the channel. State that this one expects `VERDICT: FAIL` because Ticketing publishes its own
  database as a channel. The book prints both. The printed responsiveness and scalability
  commands MUST NOT set `LATENCY_WINDOW` on the command line; they run at the server default
  and the README explains `LATENCY_WINDOW=1m` as an option, because at one minute the tickets
  a reader filed before typing the command have usually slid out of the window.

  The server MUST register under the exact name `sysops-fitness`, so its tools are
  addressed as `mcp__sysops-fitness__<tool>`:
  `claude mcp add sysops-fitness -- python3 "$PWD/mcp-tools/sysops_mcp_server.py"`. This
  name is quoted in the book text and in every `--allowedTools` list, so it is fixed, not
  yours to choose; do not rename it or derive it from the directory name.

  **Use these exact ADL paths and invent no others. Do NOT create, rewrite, or emit an
  `adl/` directory of your own, not even a faithful copy.** These files already exist in the
  repository this output is dropped into; they are hand-maintained, they carry wording the
  book quotes verbatim, and a generated copy silently competes with the canonical one the
  moment anybody syncs the tree. Reference these paths, and every `claude -p` command you
  write must `Read` a path that exists:

  - `adl/actual/sysops-static-quantum.adl` - the static coupling ADL (the two
    data-ownership ASSERTs). Used by the data-ownership fitness function.
  - `adl/actual/sysops-data-consistency.adl` - one ASSERT: once the broker is drained, the
    two databases hold the same set of ticket keys. Used by the cross-database consistency
    fitness function, whose command must `Read` it like every other one does. Never put
    the rule only in the prompt string; the ADL states the rule, the prompt says how to
    observe it.
  - `adl/actual/sysops-dynamic-quantum.adl` - the saga ADL as the system actually behaves,
    both hops asynchronous. Used by the communication-style fitness function, passing case.
  - `adl/coupling/saga-pass.adl` - the passing saga variant for the teaching contrast.
  - `adl/coupling/saga-fail.adl` - the failing saga variant, which declares
    Ticket Creation -> Assignment as synchronous while the running system carries it over
    the broker. Used to show the communication fitness function going red.
  - `adl/responsiveness/sysops-resp.adl` - the system-wide responsiveness CAPABILITY
    (`p95 < 15ms`). Used by the responsiveness fitness function.
  - `adl/responsiveness/sysops-scalability-resp.adl` - the per-service responsiveness and the
    `max 5000 concurrent users` scalability CAPABILITIES. Used by the scalability fitness
    function.

  `adl/actual/sysops-static-quantum.adl` is read by TWO different fitness functions, and they
  are not the same one. One asks whether each service reaches its own DOMAIN's database, which
  is what the two ASSERTs state. The other asks whether each QUANTUM's database is touched only
  by services placed `WITHIN` that quantum, which no ASSERT states. Document both. The quantum
  fitness function returns PASS on this system while a quantum boundary is in fact crossed
  (`notification-service` sits `WITHIN Notification Quantum` and reaches `ticketing-db`),
  because the `WITHIN` clauses are placement declarations that nothing makes enforceable. Say
  so plainly in the README rather than hiding it: a fitness function that passes because the
  rule was never written is the most useful thing this ADL demonstrates.

  A responsiveness rule DOES ship in the ADLs. Never write that the reader must supply a
  threshold of their own, and never invent one: hold the running system to the threshold the
  ADL declares.

  A command that tells the agent to read a file that does not exist is a defect. Do not
  shorten, flatten, or rename these paths, and do not place them at the repository root.

  State the tool count, if you state one at all, by counting the tools you actually
  generated. A README that says one number and lists another is a defect.

## Names the book prints (pinned)

The chapter that walks this system prints the following verbatim. A regeneration is free to
change anything else; these stay exactly as written, because a reader will paste them.

- Layout: the Helm umbrella chart at `charts/sysops-d`; scripts under `scripts/` as
  `build-images.sh`, `load-images.sh`, `walk-ticket-lifecycle.sh`; the MCP server at
  `mcp-tools/sysops_mcp_server.py` with `mcp-tools/README.md` and `mcp-tools/test_flows.py`.
- Databases: `customer-db` serving database `customer` as role `customer`, and `ticketing-db`
  serving database `ticketing` as role `ticketing`, each with its own credentials, so a
  service pointed at the other domain's database cannot log in and its pod fails readiness.
  `DB_URL` values are therefore exactly `postgresql://customer-db:5432/customer` and
  `postgresql://ticketing-db:5432/ticketing`.
- The Customer domain's ticket table is `tickets`, with columns `ticket_key`,
  `customer_id`, `description`, `location`, `status`, `created_at`; the book seeds a row
  into it with `psql -U customer -d customer`.
- The BAD seed is `kubectl -n sysops-d set env deploy/assignment-service
  DB_URL=postgresql://customer-db:5432/customer`, and the revert is the same command with
  the ticketing value. The seeded service is `assignment-service`.
- Broker: exchange `sysops.tickets`, queues `ticket.created` (consumer `assignment-service`)
  and `expert.assigned` (consumer `notification-service`), no `.q` suffix.
- Experts: eight, seeded in `Austin, TX`, `Boston, MA`, `Denver, CO` and `Seattle, WA`;
  a ticket whose location has no available expert falls back to any available expert, and
  only an exhausted pool leaves a ticket `UNASSIGNED`. Expert ids are `expert-1` through
  `expert-8`, and the customer UI's Tickets tab shows the assigned expert id.
- Grafana: the dashboard is titled `Sysops Squad D: service RED`, in folder
  `Sysops Squad D`, and its table panel is titled `p95 vs the ADL responsiveness threshold
  (15 ms)`. Call the declared number a threshold everywhere, never a budget; the ADL's own
  ASSERT says "at or below threshold" and so does the book.
- MCP tool names: `get_service_db_config`, `get_db_connections`, `get_queue_depth`,
  `get_ticket_key_hash`, `get_ticket_key_diff`, `get_communication_edges`,
  `get_service_latency`, `find_traces`, `get_trace_spans`; nine, no more, no fewer.
- `get_communication_edges` signals a blind synchronous view with a warning string that
  begins `BLIND:`; `get_db_connections` on Istio reports
  `istio_tcp_connections_opened_total` as cumulative since the sidecars started and says so in
  its output, because the book uses that to show a corrected configuration whose runtime
  view still remembers the crossing.

## Acceptance criteria

- **Every service builds into an image with Docker alone:** `docker build` succeeds
  for all six services with no language toolchain on the host. The unit tests pass in
  both ecosystems (`./mvnw` for the Java modules, each Python service with its own
  tooling); those local commands are for development and generation-time verification,
  and are not required to build the images or deploy the system.
- `helm install` (umbrella chart) brings up the six services (three Python, three
  Java), the two PostgreSQL databases, the message broker, and the SPAs; the whole
  ticket lifecycle works end to end, with or without Istio/observability present. "Work end to
  end" means **driven through the two browser SPAs** (register, create, watch it assign,
  complete) - not only via direct `curl` calls - with each panel populating in the
  browser. A UI is reachable by port-forwarding **only that UI** (the SPA reverse-proxies
  its API calls same-origin); no per-service port-forward and no CORS are required.
- **Observability is verifiable, not merely wired** (on a cluster with the Prometheus Operator
  and Grafana/Tempo): every service's PodMonitor target is UP and its metrics carry a `service`
  label; the dashboard shows non-zero per-service request rate and real p95/p99 under load; and
  a single created ticket appears in Grafana's Tempo view as ONE trace spanning
  `ticket-creation -> assignment -> notification` across the broker - not three disconnected
  traces. The responsiveness MCP tools return that per-service latency and per-hop span timing.
- **The ADL holds:** every service accesses only its own domain database; each
  service's communication style matches its ADL `DEFINE COMMUNICATION` declaration
  (async over the broker where declared, synchronous otherwise); Customer services
  are Python and Ticketing services are Java.
- **The fitness-function MCP server works end to end:** it registers with Claude Code, the
  data-ownership fitness function reports `VERDICT: PASS` on the healthy system and, after the
  BAD-seed points a Ticketing service's `DB_URL` at the customer database, `VERDICT: FAIL`
  naming the service, the database, and the ASSERT it breaks; and the offline parser tests
  (`python3 mcp-tools/test_flows.py`) pass.
- When the system is quiescent, the ticket-key sets in the two databases are equal.
- **Tracing is VERIFIED, not merely configured.** Before you claim the system is done, drive
  a real ticket through it, then query Tempo and confirm that ONE trace genuinely contains
  spans from ticket-creation-service, assignment-service AND notification-service, and that
  Tempo's list of known service names includes every service that should be emitting. A
  correct-looking endpoint setting is not evidence. If only some services appear, the export
  is broken even though nothing logged an error; fix it before finishing.
- **The README MUST open with a PREREQUISITES section that names every tool and links its
  install page.** Not a sentence saying what is needed: a section, listing each tool, what it
  is for, and where to get it. Organize it in three tiers, because they are not all required:
  (1) build and deploy, Docker plus `kubectl`, Helm and a local Kubernetes, with an install
  link for each and a note that the multi-stage Dockerfiles mean no JDK, Maven, Python or Node
  is needed on the host; (2) run the fitness functions, the agent itself (Claude Code, install
  page `https://code.claude.com/docs/en/setup`) and Python 3.9+ for the MCP server, noting it
  is standard library only with nothing to `pip install`; (3) only for the fitness functions
  that observe runtime behavior, the mesh and the observability stack, saying which ones need
  each so a reader installs a layer only when a fitness function calls for it. Tier 3 links
  each install page, and it also points, once and prominently, at `../kubernetes-setup/README.md`
  (a hand-maintained directory beside this tree, not yours to write) as the single ordered
  walkthrough of those installs with the values files the chart assumes; the Istio and
  Observability sections below still carry the chart-specific details (namespace label,
  sidecar PodMonitor, dashboard sidecar settings), and they point at the same file for the
  installs themselves. A reader arriving at a bare machine must be able to get to a passing
  fitness function without guessing what to install. Close the section by reassuring a reader who is new to Kubernetes, since the
  three tiers read as a long list of installs and tier 3 is optional: point at the two worked
  labs that walk these installs step by step, `https://www.dijure.com/labs/lab_istio-sandbox/`
  and `https://www.dijure.com/labs/lab_prometheus-grafana/`, and at the full catalog of
  interactive O'Reilly labs on the fundamentals these instructions assume,
  `https://www.dijure.com/labs/`, telling the reader to search it for Deployments, Services, or
  Helm.
- **Document how to install the mesh, not just how to use it.** The README must say that
  nothing in this repo installs Istio, link the official install page at
  `https://istio.io/latest/docs/setup/getting-started/#install`, and name the `demo` profile
  as the one these instructions assume. Do NOT write that `demo` is the only profile that
  turns on the telemetry the runtime fitness functions read: `default` emits the same
  `istio_requests_total` series, and a reader running `default` who is told otherwise will
  go reinstall the mesh when the real cause of an empty query is almost always the missing
  sidecar PodMonitor below. Say that `demo` is what these instructions assume and were
  exercised against, and that `default` also works. A reader on a bare cluster otherwise
  finds namespace labeling instructions for a mesh they do not have.
- **A PodMonitor for the sidecars must be VERIFIED to produce targets, not merely written.**
  Do NOT set `targetPort: 15020` on it. The Prometheus Operator resolves `targetPort` against
  ports DECLARED in the pod spec, and an injected `istio-proxy` container declares none, so
  the target is silently dropped: the PodMonitor exists, reads correctly, and scrapes nothing.
  Build the address from the pod IP with a relabeling instead
  (`sourceLabels: [__meta_kubernetes_pod_ip]`, `targetLabel: __address__`,
  `replacement: $1:15020`). Before claiming observability works, query Prometheus for
  `count(up{job=~".*istio-proxy.*"})` and for `istio_requests_total`, and confirm both are
  non-zero. A file that exists is not a target that scrapes.
- **The reader's Prometheus must actually scrape the mesh.** If the runtime flow source is
  Istio, sidecar metrics such as `istio_requests_total` do NOT reach a stock
  kube-prometheus-stack install on their own. Ship the PodMonitor (or scrape config) that
  collects the `istio-proxy` container's `/stats/prometheus` endpoint, and document it in
  the observability setup, otherwise every synchronous-edge fitness function runs blind.
- Ship it as a normal open-source repo (the repository this lands in already carries an Apache 2.0 `LICENSE` at its root, so do not write one) with a top-level README
  with full instructions to build (`docker build`, plus the local `./mvnw`/Python
  builds), deploy (build and load the local images, then `helm install`, and document
  the registry override), access (`kubectl port-forward` commands and URLs for both UIs
  and the service APIs), walk the ticket lifecycle, and how observability is wired.

Make reasonable decisions about internal structure and proceed. Do not ask
clarifying questions about code organization.
