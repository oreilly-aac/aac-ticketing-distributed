# Sysops Squad D

A distributed trouble-ticket system built to satisfy an Architecture Definition Language (ADL)
specification: six independently deployable services across two business domains, each domain
with its own PostgreSQL database, an asynchronous saga over RabbitMQ between them, two React
single-page apps, and an MCP server that lets an AI agent act as the system's fitness function.

| Domain | Language | Services | Database |
|---|---|---|---|
| Customer | Python (FastAPI) | `registration-service`, `profile-service`, `ticket-creation-service` | `customer-db` |
| Ticketing | Java (Spring Boot) | `assignment-service`, `notification-service`, `ticket-completion-service` | `ticketing-db` |

The two domains never call each other and never touch each other's database. The only bridge
is the message broker: `ticket-creation-service` publishes `ticket.created`,
`assignment-service` consumes it and publishes `expert.assigned`, `notification-service`
consumes that. Both hops are asynchronous; the saga is choreographed and eventually consistent.

## Prerequisites

Three tiers. Only the first is needed to build and run the system.

### Tier 1: build and deploy

| Tool | What it is for | Install |
|---|---|---|
| Docker | builds every image (the multi-stage Dockerfiles compile inside the containers) | https://docs.docker.com/get-docker/ |
| kubectl | talks to the cluster, port-forwards the UIs | https://kubernetes.io/docs/tasks/tools/ |
| Helm | installs the umbrella chart | https://helm.sh/docs/intro/install/ |
| A local Kubernetes | kind, minikube, or Docker Desktop's Kubernetes | https://kind.sigs.k8s.io/docs/user/quick-start/ , https://minikube.sigs.k8s.io/docs/start/ , https://docs.docker.com/desktop/kubernetes/ |

No JDK, Maven, Python, `uv` or Node is needed on the host: each service's Dockerfile has a
builder stage on the language's LTS base image that compiles and packages, and a slim runtime
stage that receives only the artifact. `docker build` alone produces a runnable image.

### Tier 2: run the fitness functions

| Tool | What it is for | Install |
|---|---|---|
| Claude Code | the agent that reads the ADL, calls the tools and judges | https://code.claude.com/docs/en/setup |
| Python 3.9+ | runs the MCP server, which is standard library only: nothing to `pip install` | https://www.python.org/downloads/ |

### Tier 3: only for the fitness functions that observe runtime behaviour

| Layer | Which fitness functions need it | Install |
|---|---|---|
| Istio (service mesh), or Cilium with Hubble | communication style (3), pain distance (5), and the runtime corroboration of data ownership (1) read the flows between pods | https://istio.io/latest/docs/setup/getting-started/#install |
| kube-prometheus-stack (Prometheus Operator, Grafana) | responsiveness (6) and scalability (7) read the latency histograms; 3 and 5 read the mesh telemetry through Prometheus | https://github.com/prometheus-community/helm-charts/tree/main/charts/kube-prometheus-stack |
| Tempo | responsiveness (6) and end-to-end tracing (8) read traces | https://grafana.com/docs/tempo/latest/setup/helm-chart/ |

Nothing in this repository installs the mesh or the observability stack; the app builds,
deploys and runs correctly without them (metrics are still exposed, trace export becomes a
warning). Install a layer only when a fitness function calls for it; the table in
[mcp-tools/README.md](mcp-tools/README.md) lists which one needs what.

New to Kubernetes? The three tiers read as a long list of installs, and tier 3 is optional.
Two worked labs walk these installs step by step: the Istio sandbox at
https://www.dijure.com/labs/lab_istio-sandbox/ and the Prometheus and Grafana lab at
https://www.dijure.com/labs/lab_prometheus-grafana/ . The full catalog of interactive O'Reilly
labs on the fundamentals these instructions assume is at https://www.dijure.com/labs/ ;
search it for Deployments, Services, or Helm.

## Repository layout

```
customer/                       Customer domain (Python)
  registration-service/         pyproject.toml, Dockerfile, src/, tests/
  profile-service/
  ticket-creation-service/
ticketing/                      Ticketing domain (Java): Maven multi-module, Maven Wrapper
  pom.xml, mvnw, mvnw.cmd, .mvn/wrapper/
  ticketing-common/             shared library: schema migrations, entities, message contracts
  assignment-service/           one module (and Dockerfile) per service
  notification-service/
  ticket-completion-service/
ui/
  customer-web/                 React SPA + nginx reverse proxy (Customers, Tickets, Experts)
  iphone-web/                   React SPA + nginx reverse proxy (view and complete a ticket)
charts/sysops-d/                Helm umbrella chart: a subchart per service, the two databases,
                                the broker and the SPAs, plus PodMonitors and the Grafana dashboard
scripts/
  build-images.sh               docker build for all eight images
  load-images.sh                kind load / minikube image load / push to a local registry
  walk-ticket-lifecycle.sh      the ticket lifecycle, all seven stages, through the two SPA proxies
mcp-tools/
  sysops_mcp_server.py          the sysops-fitness MCP server (nine read-only tools)
  test_flows.py                 offline unit tests for the pure parsers
  README.md                     registering the server and the eight fitness functions
adl/                            the ADL files the fitness functions read (hand-maintained)
```

## Build

### With Docker alone (the reproducible path)

```bash
scripts/build-images.sh                        # local/<name>:latest for all eight images
IMAGE_TAG=build-1 scripts/build-images.sh      # or a fresh tag per build (recommended)
```

Each image can also be built by hand; the Java services use the `ticketing/` directory as
their build context because the multi-module build needs the parent pom and the wrapper:

```bash
docker build -t local/registration-service:latest customer/registration-service
docker build -f ticketing/assignment-service/Dockerfile -t local/assignment-service:latest ticketing
docker build -t local/customer-web:latest ui/customer-web
```

Pinned runtimes (verified at generation time): Java 25 (LTS) on `eclipse-temurin:25-jdk` and
`25-jre-alpine`, Spring Boot 4.1.1; Python 3.14 on `python:3.14-slim`, FastAPI 0.141; Node 24
(LTS) on `node:24-alpine` for the SPA builds, served by `nginx:1.30-alpine`; PostgreSQL
`postgres:18-alpine`; RabbitMQ `rabbitmq:4.3-management-alpine`.

### Local toolchain builds (development and unit tests, not required to deploy)

```bash
cd ticketing && ./mvnw test                    # Java: the wrapper downloads Maven, needs only a JDK
cd customer/registration-service && uv sync --extra test && uv run pytest    # each Python service
cd ui/customer-web && npm ci && npm run build  # each SPA
```

## Deploy

Every local Kubernetes distribution needs an explicit image load step. Under the chart's
`IfNotPresent` pull policy a node keeps serving whatever image already carries the tag, so a
rebuild that was never loaded is a stale binary in a crash loop. Prefer a fresh tag per build
over `:latest` anywhere a rebuild must actually take effect.

```bash
# kind
scripts/load-images.sh kind                    # KIND_CLUSTER=<name> if not "kind"
helm install sysops charts/sysops-d -n sysops-d --create-namespace

# minikube
scripts/load-images.sh minikube
helm install sysops charts/sysops-d -n sysops-d --create-namespace

# Docker Desktop: its Kubernetes runs its own containerd and does NOT share the Docker image
# store, so push to a local registry under a FRESH tag per build and point the chart at it.
docker run -d --restart=always -p 5001:5000 --name local-registry registry:2   # once
REGISTRY=localhost:5001 PUSH_TAG=build-1 scripts/load-images.sh registry
helm install sysops charts/sysops-d -n sysops-d --create-namespace \
  --set global.image.registry=localhost:5001 --set global.image.tag=build-1
```

If you built with `IMAGE_TAG=build-1`, add `--set global.image.tag=build-1` to the kind and
minikube installs too (the scripts print the exact command).

The default image name is the neutral, registry-less `local/<service>:latest`; no registry is
baked in. To pull from any registry instead, override the two values:

```bash
REGISTRY=ghcr.io/you IMAGE_TAG=build-1 PUSH=1 scripts/build-images.sh
helm install sysops charts/sysops-d -n sysops-d --create-namespace \
  --set global.image.registry=ghcr.io/you --set global.image.tag=build-1
```

`helm install` alone brings up a working system: each service's Deployment is wired to its
domain database (`DB_URL`, plus credentials from the database's Secret) and, where it uses the
broker, to RabbitMQ, all through Helm values under `global`. Nothing is patched after install.
Watch it come up with `kubectl -n sysops-d get pods -w`; the Java services take about half a
minute on first boot.

### Istio

Nothing in this repository installs Istio. Follow the official install page,
https://istio.io/latest/docs/setup/getting-started/#install ; these instructions assume and
were exercised against the `demo` profile, and `default` also works (it emits the same
`istio_requests_total` series). Then label the namespace before installing the chart, or
restart the pods after labelling:

```bash
kubectl create namespace sysops-d
kubectl label namespace sysops-d istio-injection=enabled
```

Every pod carries `proxy.istio.io/config: holdApplicationUntilProxyStarts` so a service does
not try to reach its database before the sidecar is ready; the annotation is harmless without
the mesh. Service ports are named (`http`, `tcp-postgres`, `tcp-amqp`) for protocol detection.

## Access

Reach a UI by port-forwarding only that UI. Each SPA is served by its own nginx, which
forwards the page's same-origin `/svc/<service>/...` calls to the domain services over cluster
DNS, so no per-service port-forward and no CORS are needed.

```bash
kubectl -n sysops-d port-forward svc/customer-web 8081:8080    # http://localhost:8081
kubectl -n sysops-d port-forward svc/iphone-web   8082:8080    # http://localhost:8082
```

The customer UI has three labelled areas: Customers (register, update, list), Tickets (create,
list with status and the assigned expert id), Experts (list with status). The handset UI lists
tickets, shows one, and completes it.

The service APIs are reachable the same way, through either proxy (`customer-web` proxies all
six services, `iphone-web` the two the handset needs), or directly:

| Service | Through customer-web (port 8081) | Direct port-forward |
|---|---|---|
| registration-service | `POST /svc/registration/customers`, `GET /svc/registration/customers/{id}` | `kubectl -n sysops-d port-forward svc/registration-service 8001:8080` |
| profile-service | `GET /svc/profile/customers`, `PUT /svc/profile/customers/{id}` | `... svc/profile-service 8002:8080` |
| ticket-creation-service | `POST /svc/ticket-creation/tickets`, `GET /svc/ticket-creation/tickets` | `... svc/ticket-creation-service 8003:8080` |
| assignment-service | `GET /svc/assignment/experts`, `GET /svc/assignment/experts/{id}` | `... svc/assignment-service 8004:8080` |
| notification-service | `GET /svc/notification/notifications?ticketKey=...` | `... svc/notification-service 8005:8080` |
| ticket-completion-service | `GET /svc/ticket-completion/tickets`, `POST /svc/ticket-completion/tickets/{key}/complete` | `... svc/ticket-completion-service 8006:8080` |

Every service also serves `/actuator/health`, `/actuator/health/readiness`,
`/actuator/health/liveness` and `/actuator/prometheus` on port 8080. The RabbitMQ management
UI is at `kubectl -n sysops-d port-forward svc/rabbitmq 15672:15672` (user `sysops`, password
`sysops`, both Helm values under `global.broker`).

### Themes

Both SPAs default to dark and ship a real light theme (white surfaces, dark text, the same
status colours readable on both). Three switches, all of which work: the small toggle in each
SPA's header, which persists in `localStorage`; the query parameter `?theme=light` on any page,
which wins over the stored choice for that load; and the Helm value `global.ui.theme` (`dark`
or `light`, default `dark`), which the nginx container exposes to the page so a whole deployment
can be installed light with `--set global.ui.theme=light`.

## The ticket lifecycle

A ticket passes through seven stages between a customer registering and an expert completing
the work:

1. Register a customer / update the profile (`registration-service`, `profile-service`).
2. Create a ticket (`ticket-creation-service`): stored in `customer-db`, `ticket.created` published.
3. Assignment (`assignment-service`): consume the message, record it in `ticketing-db`, match
   an expert by location, store the ticketing view, set the expert's status, publish `expert.assigned`.
4. Notification (`notification-service`): consume `expert.assigned`, email the customer (stub).
5. Ticket routing (`notification-service`): email the expert's device (stub, Expert 1,
   `wmrichards1@gmail.com`).
6. Expert status: ASSIGNED on assignment, AVAILABLE again on completion.
7. Ticket completion (`ticket-completion-service`): mark COMPLETE, free the expert.

Walk all seven from a shell, through the two SPA proxies exactly the way a browser would:

```bash
scripts/walk-ticket-lifecycle.sh
```

It port-forwards the two UIs, prints one line per stage, and completes the ticket at the end
(`KEEP_OPEN=1` leaves it open for the handset UI). Or drive it from the browser: register a
customer and create a ticket at http://localhost:8081 , watch the Tickets area go from CREATED
to ASSIGNED with an expert id, then open http://localhost:8082 , select the ticket and complete
it; the expert turns AVAILABLE again in the Experts area.

Email is a logging stub: `kubectl -n sysops-d logs deploy/notification-service -c notification-service | grep EMAIL`.

### The expert pool

`assignment-service` seeds eight experts on boot, idempotently (each is created only if its id
is absent): `expert-1` through `expert-8`, two each in `Austin, TX`, `Boston, MA`, `Denver, CO`
and `Seattle, WA`, all AVAILABLE. A ticket whose location has no available expert falls back
to any available expert; only an exhausted pool leaves a ticket `UNASSIGNED`. Assignment
consumes one expert per ticket, so a reader who creates tickets without completing them gets
there after eight: every further ticket is left `UNASSIGNED` and `assignment-service` logs that
no expert was available. Two recoveries: complete the open tickets from the handset SPA
(http://localhost:8082 ), which frees their experts, or reinstall the chart for a fresh pool
(`helm uninstall sysops -n sysops-d`, then install again; the databases are on `emptyDir`
unless `persistence.enabled` is set on the db subcharts).

## Data ownership and the ticket key

Every service accesses only its own domain's database: `customer-db` (database `customer`,
role `customer`) only by the three Customer services, `ticketing-db` (database `ticketing`,
role `ticketing`) only by the three Ticketing services. Each database has its own credentials,
so a service pointed at the other domain's database cannot log in and fails readiness.

The boundary is machine-checkable: every service, Python and Java alike, publishes the
database it reaches in ONE uniform Deployment env var, `DB_URL`, holding a
`postgresql://<host>:5432/<db>` URL. The values are exactly
`postgresql://customer-db:5432/customer` and `postgresql://ticketing-db:5432/ticketing`. The
Java services build their JDBC URL from it (`jdbc:${DB_URL}`), the Python services use it
directly, and the fitness tool reads that one variable for every service.

A ticket is represented in both domains: the Customer domain's `tickets` table (columns
`ticket_key`, `customer_id`, `description`, `location`, `status`, `created_at`) holds the
customer's view, the Ticketing domain's `tickets` table holds the processing view (assigned
expert, status, completion). The shared ticket key, a short UUID minted at creation, is the
correlation id on the broker messages and the primary key in both. When the system is
quiescent (broker drained), the set of ticket keys in `customer-db` equals the set in
`ticketing-db`. The customer UI joins the two views in the browser on that key; the two
databases are never joined server-side.

Broker resources: exchange `sysops.tickets` (topic), queues `ticket.created` (consumer
`assignment-service`) and `expert.assigned` (consumer `notification-service`). Both sides
declare them idempotently, and the consumer tags name the consuming service.

## Observability

Wired, not required: with the stack absent, metrics are still exposed and trace export degrades
to a warning.

### Metrics

Every service exposes `/actuator/prometheus` and emits ONE request-latency histogram,
`http_server_requests_seconds`, labelled `method`, `uri` (the route template) and `status`:
Java via Micrometer with `management.metrics.distribution.percentiles-histogram.http.server.requests=true`,
Python via a `prometheus_client` Histogram of the same name recorded in an HTTP middleware.
Requests under `/actuator` are neither measured nor traced in either language (Java: an
`ObservationPredicate` rejects them; Python: `excluded_urls="actuator"` on the FastAPI
instrumentation and a skip in the middleware), because Kubernetes probes and the scrape loop
would otherwise swamp the trace store.

On a cluster with the Prometheus Operator (kube-prometheus-stack), the chart renders a
PodMonitor per application service (only when the CRD is present), each relabeling the pod's
`app.kubernetes.io/name` onto a `service` metric label so every series is attributable. The
databases, the broker and the SPAs have no PodMonitor. The scrape interval is
`global.observability.scrapeInterval` (default `15s`). Do not add `prometheus.io/scrape`
annotations on an Operator cluster (they cause a second, service-unlabelled scrape); for a
plain annotation-based Prometheus with no Operator, set
`global.observability.prometheusAnnotations=true` and `global.observability.podMonitors=false`.

Verify: `count(up{job=~"sysops-d/.*"})` in Prometheus should be 6 and
`http_server_requests_seconds_count{namespace="sysops-d"}` should carry a `service` label on
every series.

### The mesh's own telemetry

Istio sidecar metrics such as `istio_requests_total` do NOT reach a stock kube-prometheus-stack
on their own. The chart ships a second PodMonitor, `<release>-istio-proxy`, that scrapes the
`istio-proxy` container's `/stats/prometheus` on port 15020 of every pod in the release. It
deliberately does not use `targetPort: 15020`: the Operator resolves `targetPort` against ports
DECLARED in the pod spec, and an injected sidecar declares none there, so such a PodMonitor
would exist, read correctly, and scrape nothing. The address is built from the pod IP with a
relabeling instead. Verify it scrapes before trusting any runtime fitness function:

```
count(up{job=~".*istio-proxy.*"})        # non-zero (11 on this system: 6 services, 2 dbs, broker, 2 SPAs)
sum(istio_requests_total{destination_workload_namespace="sysops-d"})   # non-zero after a lifecycle walk
```

If a runtime-flow query comes back empty, the cause is almost always this PodMonitor not
scraping (or the namespace not being sidecar-injected), not the Istio profile.

### Traces

Every service exports OTLP traces to the in-cluster Tempo directly, sampled at 1.0 by default
(`global.observability.tracing`, endpoint default `http://tempo.observability:4318`). Java gets
the Spring Boot 4.x environment variable `MANAGEMENT_OPENTELEMETRY_TRACING_EXPORT_OTLP_ENDPOINT`
with the full `/v1/traces` path (the 3.x key, `management.otlp.tracing.endpoint`, is silently
ignored by 4.x); Python gets `OTEL_EXPORTER_OTLP_ENDPOINT` as the base URL (the SDK appends
`/v1/traces`) and `OTEL_SERVICE_NAME`.

A single ticket lifecycle is ONE trace, `ticket-creation (Python) -> ticket.created ->
assignment (Java) -> expert.assigned -> notification (Java)`, because the trace context
propagates across each broker hop: the pika instrumentation injects the W3C `traceparent` into
the message headers of a publish made inside the request span, Spring AMQP's listener and
template observations (`spring.rabbitmq.listener.simple.observation-enabled`,
`spring.rabbitmq.template.observation-enabled`) continue it, and the Java services define only
a `MessageConverter` bean, never a `RabbitTemplate` bean, so Boot's auto-configured template
carries the ObservationRegistry. Verified on this system: one trace with 12 spans from all
three services, per-hop gaps of tens of milliseconds.

In Grafana, Explore with the Tempo datasource and search
`{resource.service.name="ticket-creation-service" && name="POST /tickets"}`. The Grafana ->
Tempo datasource (port 3200) is a one-time cluster resource, not shipped by this chart.

### Dashboard

The chart ships `Sysops Squad D: service RED` as a ConfigMap labelled `grafana_dashboard: "1"`
with the annotation `grafana_folder: Sysops Squad D`, which the kube-prometheus-stack Grafana
sidecar imports (it must watch this namespace, `grafana.sidecar.dashboards.searchNamespace=ALL`,
and it files the dashboard under the folder only when
`grafana.sidecar.dashboards.folderAnnotation=grafana_folder` is set on the stack). Per-service
panels: request rate, error rate, p50/p95/p99, and a table titled
`p95 vs the ADL responsiveness threshold (15 ms)` that colours a service red at or above the
threshold the ADL declares. The dashboard notes that the BETWEEN-services (per-hop) latency is
a trace property, read from Tempo.

## The fitness functions

`mcp-tools/sysops_mcp_server.py` is the `sysops-fitness` MCP server: nine read-only tools that
give Claude Code eyes on the running system, so the agent itself is the fitness function.
[mcp-tools/README.md](mcp-tools/README.md) covers registering it
(`claude mcp add sysops-fitness -- python3 "$PWD/mcp-tools/sysops_mcp_server.py"`), the eight
`claude -p` commands (data ownership, cross-database consistency, communication style, quantum
placement, pain distance, responsiveness, scalability, end-to-end tracing across the broker),
the BAD seed that makes data ownership go red and its revert, and the CLI mode. The offline
parser tests run with `python3 mcp-tools/test_flows.py`.

One thing worth knowing before you run them: `adl/actual/sysops-static-quantum.adl` is read by
two different fitness functions. Data ownership checks the two ASSERTs it states (each domain's
database is accessed only by that domain's services) and passes. Quantum placement checks
whether each quantum's database is touched only by services placed `WITHIN` that quantum, a rule
the file never asserts, and also passes, even though `notification-service` sits `WITHIN
Notification Quantum` and reaches `ticketing-db`. The `WITHIN` clauses are placement
declarations that nothing makes enforceable. A fitness function that passes because the rule
was never written is the most useful thing this ADL demonstrates.

## License

Apache License 2.0, see [LICENSE](LICENSE).
