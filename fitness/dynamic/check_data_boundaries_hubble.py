#!/usr/bin/env python3
"""
Dynamic data-boundary fitness function for Sysops Squad D (Part 2, pillar 2) -
the Cilium/Hubble variant.

Same assertion as the Istio variant (check_data_boundaries_runtime.py), read from a
different runtime substrate. Where the Istio check reads a service mesh's Prometheus
metrics, this reads Cilium's eBPF network flows through Hubble - no sidecars. It is
derived from adl/actual/sysops-static-quantum.adl and asserts that every service only
*connected* to its own domain's database at runtime:

  ASSERT(Customer Database is only accessed by Customer Domain Services)
  ASSERT(Ticketing Database is only accessed by Ticketing Domain Services)

The ADL is the constant; the observability source is the variable. Istio (sidecar
mesh) and Cilium/Hubble (eBPF CNI) are two ways to answer the same runtime question:
which service actually opened a connection to which database?

Prereqs: the cluster's CNI is Cilium with Hubble enabled, the `hubble` CLI is
installed, and this script can reach a Hubble relay. Port-forward it first:

  kubectl -n kube-system port-forward svc/hubble-relay 4245:80

Config (env):
  HUBBLE_SERVER   default localhost:4245
  HUBBLE_TLS      default false  (set true if the relay serves TLS to clients)
  HUBBLE_BIN      default hubble (path to the hubble CLI)
  NAMESPACE       default sysops-d
  DB_PORT         default 5432   (PostgreSQL)
  HUBBLE_LAST     default 5000   (how many recent flows to scan from the buffer)
  HUBBLE_SINCE    optional       (e.g. "60s" or an RFC3339 time; scope to flows
                                  since then instead of the last N - useful right
                                  after applying an enforcement policy so stale
                                  pre-policy flows in the buffer do not count)

Usage:
  python3 check_data_boundaries_hubble.py
  HUBBLE_SERVER=localhost:4245 NAMESPACE=sysops-d python3 check_data_boundaries_hubble.py

Exit 0 = green; exit 1 = a runtime violation; exit 2 = inconclusive (no DB traffic
observed in the flow buffer - generate some workflow traffic and retry).
"""
import json
import os
import subprocess
import sys

# --- Model derived from the ADL (adl/actual/sysops-static-quantum.adl) ---
DOMAIN_SERVICES = {
    "customer":  ["registration-service", "profile-service", "ticket-creation-service"],
    "ticketing": ["assignment-service", "notification-service", "ticket-completion-service"],
}
DOMAIN_DB = {"customer": "customer-db", "ticketing": "ticketing-db"}
DATABASES = set(DOMAIN_DB.values())
SERVICE_DOMAIN = {s: d for d, ss in DOMAIN_SERVICES.items() for s in ss}

HUBBLE_SERVER = os.environ.get("HUBBLE_SERVER", "localhost:4245")
HUBBLE_TLS = os.environ.get("HUBBLE_TLS", "false").lower() in ("1", "true", "yes")
HUBBLE_BIN = os.environ.get("HUBBLE_BIN", "hubble")
NAMESPACE = os.environ.get("NAMESPACE", "sysops-d")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
HUBBLE_LAST = os.environ.get("HUBBLE_LAST", "5000")
HUBBLE_SINCE = os.environ.get("HUBBLE_SINCE", "")


def _canon(name, candidates):
    """Map a Hubble workload/pod name to a known service or database name.

    Hubble reports the workload name (e.g. 'assignment-service') or, falling back,
    a pod name ('assignment-service-5648c6bfdc-svznp'). Both must resolve to the
    canonical name; anything that matches nothing is noise and is dropped.
    """
    for c in candidates:
        if name == c or name.startswith(c + "-"):
            return c
    return None


def _endpoint_name(ep):
    wl = ep.get("workloads") or []
    if wl and isinstance(wl[0], dict) and wl[0].get("name"):
        return wl[0]["name"]
    return ep.get("pod_name", "")


def observe_flows():
    cmd = [HUBBLE_BIN, "observe", "--server", HUBBLE_SERVER,
           f"--tls={'true' if HUBBLE_TLS else 'false'}",
           "--namespace", NAMESPACE, "--to-port", str(DB_PORT),
           "-o", "json"]
    cmd += ["--since", HUBBLE_SINCE] if HUBBLE_SINCE else ["--last", str(HUBBLE_LAST)]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        sys.stderr.write(out.stderr)
        raise SystemExit(f"hubble observe failed (rc={out.returncode}); is the relay "
                         f"port-forwarded at {HUBBLE_SERVER}?")
    for line in out.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            f = json.loads(line)
        except json.JSONDecodeError:
            continue
        yield f.get("flow", f)


def main():
    # service -> set of governed databases it actually connected to at runtime.
    # Count only SUCCESSFUL (FORWARDED) connections: a connection a
    # CiliumNetworkPolicy DROPPED never reached the database, so it is not a
    # boundary crossing - which is exactly how enforcement turns this check green.
    connected = {}
    for fl in observe_flows():
        if fl.get("verdict", "FORWARDED") != "FORWARDED":
            continue
        l4 = fl.get("l4", {}).get("TCP", {})
        if l4.get("destination_port") != DB_PORT:
            continue
        svc = _canon(_endpoint_name(fl.get("source", {})), SERVICE_DOMAIN)
        db = _canon(_endpoint_name(fl.get("destination", {})), DATABASES)
        if svc and db:
            connected.setdefault(svc, set()).add(db)

    print(f"Dynamic data-boundary check via Cilium/Hubble  "
          f"(server={HUBBLE_SERVER}, namespace={NAMESPACE})\n")
    violations = []
    checked = 0
    for svc, domain in SERVICE_DOMAIN.items():
        allowed = DOMAIN_DB[domain]
        dbs = connected.get(svc, set())
        if not dbs:
            print(f"  .  {svc} ({domain} domain): no DB flows observed yet")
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
        print("  -> VIOLATED at runtime (observed by Hubble).")
        sys.exit(1)
    if checked == 0:
        print("INCONCLUSIVE: no database flows in the buffer. Generate workflow traffic and retry.")
        sys.exit(2)
    print(f"PASS: all {checked} services connected only to their own domain database.")
    sys.exit(0)


if __name__ == "__main__":
    main()
