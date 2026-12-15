# Static data-boundary fitness function (deterministic counterpart)

> **This example's primary method is the agent as the fitness function** - it reads the
> ADL and the live system and judges (see [`../../mcp-tools/README.md`](../../mcp-tools/README.md)).
> This Python check is the *deterministic* pattern an agent could **generate**: a
> fixed, CI-friendly rule that runs with no agent in the loop. Same rule, checked the
> other way.

`check_data_boundaries.py` is a fitness function derived from
[`adl/actual/sysops-static-quantum.adl`](../../adl/actual/sysops-static-quantum.adl). It reads
the **deployed Kubernetes configuration** - each service Deployment's database
connection env - and asserts that every service is *wired* to reach only its own
domain's database:

```
ASSERT(Customer Database is only accessed by Customer Domain Services)
ASSERT(Ticketing Database is only accessed by Ticketing Domain Services)
```

This is the **static** pillar: it inspects configuration, not runtime traffic. A
service whose Deployment points at the other domain's database fails the check even
if the pod never issues a query. (The **dynamic** check, using runtime traffic (Cilium/Hubble or Istio),
catches violations that config alone would miss - see `../dynamic/`.)

## Run it

Requires `python3` and `kubectl` with access to the cluster the app is deployed on.

```bash
python3 check_data_boundaries.py
# or point it at a specific context / namespace:
NAMESPACE=sysops-d python3 check_data_boundaries.py     # KUBE_CONTEXT overrides the current context
```

- **Exit 0 (green):** every service is wired to only its own domain database.
- **Exit 1 (red):** a data-boundary violation was found. Non-zero exit lets this
  gate a CI/CD pipeline, the way an architecture test fails a build.

## Demonstrate the violation (the BAD seed)

Wire the Ticketing `assignment-service` to the Customer database, re-run (it goes
red), then revert:

```bash
# BAD seed: a Ticketing service reaching into the Customer database
kubectl -n sysops-d set env deploy/assignment-service \
  DB_URL=jdbc:postgresql://customer-db:5432/customer

python3 check_data_boundaries.py     # FAIL, exit 1:
# X  assignment-service (ticketing domain) is wired to customer-db - it may only use ticketing-db

# Revert
kubectl -n sysops-d set env deploy/assignment-service \
  DB_URL=jdbc:postgresql://ticketing-db:5432/ticketing

python3 check_data_boundaries.py     # PASS, exit 0
```

## How it works

The service-to-domain and domain-to-database mappings are derived from the ADL and
encoded near the top of the script. The check pulls every Deployment in the
namespace (`kubectl get deploy -o json`), scans each service's container env for a
governed database host (in a `postgresql://<host>` URL or a bare host value), and
compares the host it is configured to reach against the one its domain owns. Any
governed database that is not the service's own domain database is a violation.
