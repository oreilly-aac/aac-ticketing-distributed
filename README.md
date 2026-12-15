# Sysops Squad D

### Architecture as Code - Specifying Architecture for Humans and Agents

Companion repository for the book *Architecture as Code* by [Neal Ford](https://nealford.com/), [Mark Richards](https://www.developertoarchitect.com/mark-richards.html)
and [Jonathan Johnson](https://www.dijure.com/) (O'Reilly). This is **Sysops Squad D** (D =
Distributed) - the distributed version of the book's *Sysops Squad* trouble-ticket
support case study.

Its sibling is **Sysops Squad M** (the monolithic version), in the separate
`aac-ticketing-monolith` repo. That repo governs code **structure** at build time;
this one governs the **data behavior of a running distributed system**, with a
different mechanism:

> **The AI agent is the fitness function.** You give Claude Code the Data ADL (the
> architecture's rules) plus MCP tools that let it observe the running system, and the
> agent itself validates that the deployed reality honors the architecture: it reads
> the rules, observes the system, and reports violations. You don't write a checker -
> you hand the agent the rules and the eyes.

The reference stack is Claude Code + Cilium/Hubble, but both are swappable: the MCP
server is standard MCP (any MCP client works), and the runtime check also runs on Istio
via `FLOW_SOURCE=istio` - see [`mcp-tools/README.md`](mcp-tools/README.md#assumptions-and-alternatives).

**New to these terms?** A **fitness function** is a check that fails when a running
system drifts from its intended architecture. An **ADL** (Architecture Definition
Language) is a short text spec of the architecture's rules - here, which services and
databases make up each architectural quantum (see
[`adl/actual/sysops-static-quantum.adl`](adl/actual/sysops-static-quantum.adl)) and how they
communicate (see [`adl/actual/sysops-dynamic-quantum.adl`](adl/actual/sysops-dynamic-quantum.adl)).
The ADLs are organized by purpose under [`adl/`](adl/) - see [`adl/README.md`](adl/README.md).
**MCP** (Model Context Protocol) is how the agent calls small tools to observe the system. A
**BAD seed** is a deliberate violation you inject to prove a check catches it, then revert.

## What the agent validates

| Check | The rule (from the ADL) | How the agent observes it | The BAD seed it catches |
|---|---|---|---|
| **Data-ownership boundary** | each database is accessed only by its own domain's services | `get_service_db_config` (config, static) + `get_db_connections` (runtime flows, dynamic) | a Ticketing service reaching into the Customer database |
| **Communication style** | each hop runs as declared (async over the broker, sync as a direct call) | `get_communication_edges` (broker channels + service flows) | an async hop the ADL does not declare (e.g. Assignment->Notification) |
| **Data consistency** | the same tickets exist in both domain databases | `get_queue_depth` + `get_ticket_key_hash` | a ticket in one domain's database but not the other |

**The headline demonstration.** Point the Ticketing `assignment-service` at
`customer-db`, then ask the agent to re-check the boundary. It reads the ADL, sees the
cross-domain connection in the live config and flows, and reports the violation
itself - a Ticketing service touching the Customer database, breaking
`ASSERT(Customer Database is only accessed by Customer Domain Services)`. Houston, we
have a problem. Prompts and a captured run are in
[`mcp-tools/README.md`](mcp-tools/README.md).

## Two ways an agent relates to a fitness function

Naming these cleanly is half the point. This repo uses the first; it keeps the second
as a deterministic counterpart:

- **The agent IS the fitness function** - it reads the ADL, observes the live system,
  and judges on demand. It reasons over ambiguous state (e.g. "wait until the system
  is quiescent") and the *same* agent generalizes to a new rule from a prompt, with no
  new code. This is the method this repo uses.
- **The agent WRITES the fitness function** - it reads the ADL and generates a
  deterministic, runnable check. The monolith example's ArchUnit tests are this; so are
  the Python checks in [`fitness/`](fitness/), kept here as the CI-friendly counterpart.
  They run forever with no agent in the loop.

## Green, red, and what you run

**Green** = a check passes (the running system honors the rule); **red** = it caught a
deliberate violation you injected (then revert). What you actually run:

- **The agent** (the primary method): Claude Code, given the ADL and the MCP tools,
  reports "conforms" or names a violation - see [`mcp-tools/README.md`](mcp-tools/README.md).
- **The deterministic scripts** ([`fitness/`](fitness/)): a Python check that prints
  `PASS`/`FAIL` and exits 0/1.
- **Not** `./mvnw test` - that only builds the images and runs the services' ordinary
  unit tests. It is not a fitness check.

## Seeing it, end to end

### 1. Use the example, or generate your own

This repo ships one captured example of the app, `sysops-squad-d/` - use it as is. Or
generate your own: hand `prompts/generate-distributed.md` to a fresh AI session in an
empty directory (no ADL - the ADL verifies, it does not build). With Claude Code:

```
mkdir /tmp/sysops-d-regen && cd /tmp/sysops-d-regen
claude --dangerously-skip-permissions "$(cat /path/to/aac-ticketing-distributed/prompts/generate-distributed.md)"
```

This run is long: two captures took 73 minutes and 146 minutes. Give it a terminal of its
own and watch it stream rather than tying up your shell. The headless `-p < file` form works
too and is the right choice when scripting the run. Generating from a
prompt is **Prompting as Code (PaC), and PaC is not idempotent** - a fresh run (a
different tool, a different model, or even the same model again) yields a different
structure. That variation is part of what the example reveals; the mechanism is what
stays stable.

### 2. Build and deploy

Follow `sysops-squad-d/README.md`, which is generated alongside the code and is always the
authoritative source for the exact build, load, install and port-forward commands. The app is
**polyglot** and laid out by domain:

```
sysops-squad-d/
  customer/         three Python/FastAPI Customer services (registration, profile, ticket-creation)
  ticketing/        Java (Spring Boot) Maven multi-module: three Ticketing services
  ui/               the two React SPAs (customer-web, iphone-web)
  charts/sysops-d/  the Helm umbrella chart (a subchart per service + the two DBs + the broker + the SPAs,
                    plus the PodMonitors and the Grafana dashboard)
  scripts/          build-images.sh, load-images.sh, walk-ticket-lifecycle.sh
```

> The directory layout is regenerated from `prompts/generate-distributed.md` and is not
> pinned by it, so a fresh generation may arrange these differently. Trust
> `sysops-squad-d/README.md` and `sysops-squad-d/scripts/` over the tree sketched above;
> nothing outside this repo's own README depends on these paths.

The two domains hand off asynchronously over a **RabbitMQ broker**; `notification-service` is
stateless in its own quantum (it holds no database). Build the **8 images** (the 6 services
plus the 2 single-page-app UIs; the two databases and the broker use stock upstream images)
with `sysops-squad-d/scripts/build-images.sh`, which needs only Docker: every Dockerfile is
multi-stage and compiles inside the container, so no JDK, Maven, Python, `uv` or Node is
required on the host. Then load them with `sysops-squad-d/scripts/load-images.sh` and `helm install` the
umbrella chart into namespace `sysops-d`.

**Every local Kubernetes distribution needs an explicit image-load step**, Docker Desktop
included: its Kubernetes runs its own containerd and does not share the Docker daemon's image
store, so under `IfNotPresent` it will keep serving a stale image of the same tag. Use
`sysops-squad-d/scripts/load-images.sh registry localhost:5001 <tag>` there, and prefer a changing tag over
`:latest`.

That build only *builds* - it never runs a fitness check. When the umbrella is up, the full
ticket lifecycle runs end to end: register a customer, create a ticket, it auto-assigns to an
expert, notifies, and completes.

### 3. Add the cluster layers a fitness function needs

The mesh and the observability stack (Istio, kube-prometheus-stack, Tempo) are installed once
per cluster, not by the chart, and only when a fitness function calls for one.
[`kubernetes-setup/`](kubernetes-setup/) is the single walkthrough: which layer each
fitness function needs, the names and settings the chart assumes, the install commands in
order with the values files they need, and the one cluster-wide resource that lives outside
the chart on purpose, the Grafana datasource for Tempo.

### 4. Run the checks as the agent (the primary method)

Register the MCP tools and give Claude Code the prompts in
[`mcp-tools/README.md`](mcp-tools/README.md):

- **Boundary:** the agent reads the ADL plus `get_service_db_config` /
  `get_db_connections`, confirms every service touches only its own domain's database,
  and then catches the bad seed (`assignment-service -> customer-db`) as a named ADL
  violation.
- **Consistency:** the agent waits for the queue to drain, fingerprints both
  databases' ticket keys, and catches an injected divergence (a ticket in one database
  only).

### 5. (Optional) Run the deterministic scripts

The same rules as CI-friendly checks the agent could have generated:
[`fitness/static/`](fitness/static/) reads the config; [`fitness/dynamic/`](fitness/dynamic/)
reads the traffic (Cilium/Hubble or Istio) and can also **enforce** the boundary with a
`CiliumNetworkPolicy` (the bad connection is dropped in the kernel, not just detected).

## What to expect

The monolith example (Sysops Squad M) shows Architecture as Code governing *how an AI
writes code*. This example shows an AI agent *being the fitness function* for a running
distributed system - reading the architecture's rules and the live system, and catching
the deployed reality drifting from the rules:

- **The boundary check** catches erosion that happens in real development: a service
  wired or connected across a domain boundary into another domain's database. The agent
  names the offending service, database, and the ASSERT it breaks.
- **The consistency check** catches something no single-database rule can express -
  the same ticket must exist in both domains' databases. It needs reasoning over live
  state (wait for quiescence, then compare), which is exactly what an agent does well.

The specific identifiers vary from run to run (Prompting as Code is not idempotent); the
mechanism is what is stable. And the deeper point is generality: the *same* agent,
given the ADL, extends to new architectural rules from a prompt - which is where the
later book intersections (stressor, business) are headed.

## About the example instance

`sysops-squad-d/` is one captured run, not a canonical implementation - the current one
was generated from `prompts/generate-distributed.md` (Java 25 / Spring Boot 4.1, RabbitMQ 4,
React 19), laid out as `customer/` + `ticketing/` + `ui/` + `charts/`. Regenerate
your own and expect a different structure; the prompt does not pin the directory layout, so
each run arranges it differently. It is self-contained (its own README,
Dockerfile per service, and Helm umbrella chart) and builds and deploys independently.
