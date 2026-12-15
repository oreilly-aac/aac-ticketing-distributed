#!/usr/bin/env python3
"""
Dynamic data-boundary fitness function for Sysops Squad D (Part 2, pillar 2).

Derived from adl/actual/sysops-static-quantum.adl. It reads ACTUAL runtime traffic from
Istio telemetry (the Prometheus metric istio_tcp_connections_opened_total) and
asserts that every service only *connected* to its own domain's database:

  ASSERT(Customer Database is only accessed by Customer Domain Services)
  ASSERT(Ticketing Database is only accessed by Ticketing Domain Services)

This is the DYNAMIC pillar. Where the static check reads configuration, this reads
what the running system actually did - so it catches a service that reaches the
wrong database at runtime even when its declared config looks correct (a hardcoded
connection, a runtime override, a rogue code path).

Prereqs: the app runs inside an Istio mesh (sidecars injected), Prometheus scrapes
Istio's metrics, and this script can reach Prometheus. Port-forward it first:

  kubectl -n istio-system port-forward svc/prometheus 9090:9090

Usage:
  python3 check_data_boundaries_runtime.py
  PROM_URL=http://localhost:9090 NAMESPACE=sysops-d python3 check_data_boundaries_runtime.py

Exit 0 = green; exit 1 = a runtime violation; exit 2 = inconclusive (no DB traffic
observed yet - generate some workflow traffic and retry).
"""
import json
import os
import sys
import urllib.parse
import urllib.request

# --- Model derived from the ADL (adl/actual/sysops-static-quantum.adl) ---
DOMAIN_SERVICES = {
    "customer":  ["registration-service", "profile-service", "ticket-creation-service"],
    "ticketing": ["assignment-service", "notification-service", "ticket-completion-service"],
}
DOMAIN_DB = {"customer": "customer-db", "ticketing": "ticketing-db"}
DATABASES = set(DOMAIN_DB.values())
SERVICE_DOMAIN = {s: d for d, ss in DOMAIN_SERVICES.items() for s in ss}

PROM_URL = os.environ.get("PROM_URL", "http://localhost:9090").rstrip("/")
NAMESPACE = os.environ.get("NAMESPACE", "sysops-d")


def promql(query):
    url = PROM_URL + "/api/v1/query?" + urllib.parse.urlencode({"query": query})
    with urllib.request.urlopen(url, timeout=15) as resp:
        return json.load(resp)["data"]["result"]


def main():
    query = (
        "sum by (source_workload, destination_service_name) "
        f'(istio_tcp_connections_opened_total{{source_workload_namespace="{NAMESPACE}"}})'
    )
    rows = promql(query)

    # service -> set of governed databases it actually connected to
    connected = {}
    for r in rows:
        src = r["metric"].get("source_workload")
        dst = r["metric"].get("destination_service_name")
        conns = float(r["value"][1])
        if src in SERVICE_DOMAIN and dst in DATABASES and conns > 0:
            connected.setdefault(src, set()).add(dst)

    print(f"Dynamic data-boundary check  (prometheus={PROM_URL}, namespace={NAMESPACE})\n")
    violations = []
    checked = 0
    for svc, domain in SERVICE_DOMAIN.items():
        allowed = DOMAIN_DB[domain]
        dbs = connected.get(svc, set())
        if not dbs:
            print(f"  .  {svc} ({domain} domain): no DB traffic observed yet")
            continue
        checked += 1
        foreign = dbs - {allowed}
        if foreign:
            for fdb in sorted(foreign):
                violations.append((svc, fdb, allowed))
                print(f"  X  {svc} ({domain} domain) CONNECTED to {fdb} at runtime "
                      f"- it may only use {allowed}")
        else:
            print(f"  OK {svc} ({domain} domain) -> {', '.join(sorted(dbs))}")

    print()
    if violations:
        print(f"FAIL: {len(violations)} runtime data-boundary violation(s).")
        print("  ASSERT(Customer Database is only accessed by Customer Domain Services)")
        print("  ASSERT(Ticketing Database is only accessed by Ticketing Domain Services)")
        print("  -> VIOLATED at runtime.")
        sys.exit(1)
    if checked == 0:
        print("INCONCLUSIVE: no database traffic observed. Generate workflow traffic and retry.")
        sys.exit(2)
    print(f"PASS: all {checked} services connected only to their own domain database.")
    sys.exit(0)


if __name__ == "__main__":
    main()
