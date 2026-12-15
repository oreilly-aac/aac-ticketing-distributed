# Dynamic data-boundary fitness function (deterministic counterpart)

> **This example's primary method is the agent as the fitness function** - it reads the
> ADL and the live traffic (via the `get_db_connections` MCP tool) and judges (see
> [`../../mcp-tools/README.md`](../../mcp-tools/README.md)). This Python check is the
> *deterministic* pattern an agent could **generate**, plus a `CiliumNetworkPolicy`
> that **enforces** the boundary. Same rule, checked (and enforced) the other way.

`check_data_boundaries_runtime.py` is a fitness function derived from
[`adl/actual/sysops-static-quantum.adl`](../../adl/actual/sysops-static-quantum.adl). It reads
**actual runtime traffic** from Istio's telemetry - the Prometheus metric
`istio_tcp_connections_opened_total` - and asserts that every service only
*connected* to its own domain database at runtime:

```
ASSERT(Customer Database is only accessed by Customer Domain Services)
ASSERT(Ticketing Database is only accessed by Ticketing Domain Services)
```

This is the **dynamic** pillar. The static check (`../static/`) reads
configuration; this reads what the running system actually did. Two runtime
substrates are supported, same assertion: **Istio** (this file,
`check_data_boundaries_runtime.py`) and **Cilium/Hubble** eBPF flows
(`check_data_boundaries_hubble.py`, no service mesh - see the bottom of this
README, plus a `CiliumNetworkPolicy` that *enforces* the boundary). It catches a
service that reaches the wrong database at runtime even when its declared config
looks correct - a hardcoded connection, a runtime override, a rogue code path. Run
both: static + dynamic together close the gap.

## Prerequisites (for the Istio variant)

The Cilium/Hubble variant needs **no service mesh** (see the bottom of this README);
Istio is not required to run this repo. For the **Istio** variant specifically:

- The app runs inside an **Istio mesh** (sidecars injected on the app namespace).
- **Prometheus** scrapes Istio's metrics (the `prometheus` addon).
- Some **workflow traffic** has run so services have opened their DB connections
  (a connection pool opens at startup, so a freshly-started system already shows
  edges).

Enabling the mesh on an existing deployment (once):

```bash
istioctl install --set profile=demo -y
kubectl apply -f https://raw.githubusercontent.com/istio/istio/release-1.26/samples/addons/prometheus.yaml
kubectl label namespace sysops-d istio-injection=enabled --overwrite
kubectl -n sysops-d rollout restart deploy      # pods come back with an Envoy sidecar
```

## Run it

```bash
kubectl -n istio-system port-forward svc/prometheus 9090:9090   # in another shell
python3 check_data_boundaries_runtime.py
# or:
PROM_URL=http://localhost:9090 NAMESPACE=sysops-d python3 check_data_boundaries_runtime.py
```

- **Exit 0 (green):** every service connected only to its own domain database.
- **Exit 1 (red):** a runtime data-boundary violation.
- **Exit 2 (inconclusive):** no DB traffic observed yet - generate workflow traffic
  and retry.

## Demonstrate the violation (the BAD seed)

Make the Ticketing `assignment-service` actually connect to the Customer database,
wait for the connection + a Prometheus scrape, re-run (it goes red), then revert:

```bash
kubectl -n sysops-d set env deploy/assignment-service \
  DB_URL=jdbc:postgresql://customer-db:5432/customer
sleep 50
python3 check_data_boundaries_runtime.py     # FAIL, exit 1:
# X  assignment-service (ticketing domain) CONNECTED to customer-db at runtime ...

kubectl -n sysops-d set env deploy/assignment-service \
  DB_URL=jdbc:postgresql://ticketing-db:5432/ticketing
```

Note: after reverting, the customer-db edge lingers in Prometheus for the metric
staleness window (~5 minutes) because the terminated bad pod's series ages out
slowly. Wait it out (or restart Prometheus) to see the check return to green.

## How it works

The service-to-domain and domain-to-database mappings are derived from the ADL. The
check queries Prometheus for `istio_tcp_connections_opened_total` grouped by
`source_workload` and `destination_service_name`, keeps the edges whose destination
is a governed database, and flags any service that connected to a database its
domain does not own. Postgres is plain TCP, but because both the service pods and
the database pods carry Envoy sidecars, the mesh records each connection with the
database's Service name as the destination.

---

## The same pillar on a different substrate: Cilium/Hubble

The ADL is the constant; the runtime observability source is a variable. Istio (a
sidecar mesh) is one way to see "which service connected to which database"; Cilium
with **Hubble** (eBPF at the kernel, no sidecars) is another. `check_data_boundaries_hubble.py`
is the same fitness function reading Hubble flows instead of Istio metrics - proven
on a Cilium cluster where the app runs with no service mesh at all.

Prereqs: the CNI is Cilium with Hubble enabled, the [`hubble`](https://github.com/cilium/hubble)
CLI is installed, and you can reach a Hubble relay:

```bash
kubectl -n kube-system port-forward svc/hubble-relay 4245:80
python3 check_data_boundaries_hubble.py            # green, exit 0
# HUBBLE_SERVER=localhost:4245 NAMESPACE=sysops-d python3 check_data_boundaries_hubble.py
```

It runs `hubble observe --to-port 5432 -o json`, keeps only **FORWARDED** (successful)
connections whose destination is a governed database, and flags any that cross a
domain boundary. Exit 0 green, 1 red, 2 inconclusive - same contract as the Istio
variant.

**BAD seed (detection):** point the Ticketing `assignment-service` at the Customer
database and Hubble records the forbidden connection:

```bash
kubectl -n sysops-d set env deploy/assignment-service DB_URL=jdbc:postgresql://customer-db:5432/customer
sleep 55
python3 check_data_boundaries_hubble.py     # FAIL, exit 1
# hubble shows: assignment-service -> customer-db:5432 ... FORWARDED (SYN)
```

### From detection to enforcement (a CiliumNetworkPolicy)

Detection tells you the boundary was crossed. Cilium can go one step further and
**prevent** it. [`cnp_data_boundaries.yaml`](cnp_data_boundaries.yaml) - two
`CiliumNetworkPolicy` objects derived from the same two ADL asserts - allow each
domain database to accept TCP/5432 only from its own domain's services:

```bash
kubectl -n sysops-d apply -f cnp_data_boundaries.yaml
```

With the policy applied, the misconfigured connection is dropped in the kernel
before it reaches the database - Hubble shows `assignment-service -> customer-db:5432
Policy denied DROPPED (SYN)` - and the fitness function (which counts only
successful connections) stays green: no data crossed the boundary. Because the
misconfigured pod can no longer reach any database it is pointed at, it crash-loops
its readiness probe, so the boundary-violating rollout never even takes over. Set
`HUBBLE_SINCE` (e.g. `60s`) to scope the check to flows after the policy took effect,
since the relay's flow buffer still holds pre-policy connections for a short window.

Detection (Hubble + the fitness function) and enforcement (CiliumNetworkPolicy) are
two faces of the same ADL boundary: one observes the violation, the other forbids it.

## Reading the flows in Hubble (UI and CLI)

You do not have to read the fitness script's PASS/FAIL to see the boundary - you can
watch the actual connections.

**CLI.** Port-forward the relay, then observe connections to the databases (TCP/5432):

```bash
kubectl -n kube-system port-forward svc/hubble-relay 4245:80    # one shell
hubble observe --server localhost:4245 --tls=false --namespace sysops-d --to-port 5432 --last 100
```

Each line reads `SOURCE -> DESTINATION:5432 ... VERDICT`:
- **Happy path:** every source is one of its own domain's services -
  `registration-service -> customer-db`, `assignment-service -> ticketing-db` - and
  the verdict is `FORWARDED`.
- **Problem path (after the BAD seed):** a foreign edge appears -
  `assignment-service -> customer-db:5432 ... FORWARDED` - a Ticketing service
  reaching the Customer database.
- **Enforced (CiliumNetworkPolicy applied):** that same foreign edge shows
  `Policy denied DROPPED` instead of `FORWARDED` - it never reaches the database.

Handy filters: `--to-label app=customer-db` (who touches the Customer DB),
`--verdict DROPPED` (only policy-blocked attempts), `--verdict FORWARDED` (only
successful connections), `-f` (follow live).

**Hubble UI** (a service-map dashboard, the Cilium analog of Kiali): port-forward
`svc/hubble-ui` (`kube-system`, port 80) and open it, then pick the `sysops-d`
namespace. The **service map** draws a node per service/database and an edge per
connection; the **flows table** below lists every connection with a **Verdict**
column. Happy path = edges only from each service to its own domain database, all
`FORWARDED`. Problem path = a new edge from a Ticketing service into `customer-db`
(or the reverse); with the policy applied those flows turn to `DROPPED`.
Filter the flows table by destination `customer-db` / `ticketing-db` and port `5432`
to focus on just the data-boundary connections.

Two different "reds" - don't conflate them. A `DROPPED` flow in Hubble (the UI may
color it red) means the CiliumNetworkPolicy is *working* - the connection was
blocked. That is the opposite of a red (failed) fitness check. With enforcement on,
the bad flows show `DROPPED` **and** the fitness function is **green**, because no
data actually crossed the boundary. "Red flow in Hubble" = good; "red fitness check"
= a violation got through.
