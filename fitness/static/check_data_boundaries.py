#!/usr/bin/env python3
"""
Static data-boundary fitness function for Sysops Squad D (Part 2, pillar 1).

Derived from adl/actual/sysops-static-quantum.adl. It reads the DEPLOYED Kubernetes
configuration - each service Deployment's database connection - and asserts that
every service is WIRED to connect ONLY to its own domain's database:

  ASSERT(Customer Database is only accessed by Customer Domain Services)
  ASSERT(Ticketing Database is only accessed by Ticketing Domain Services)

This is a STATIC check: it inspects configuration, not runtime traffic. A service
whose Deployment is configured to reach the other domain's database fails the
check even if the pod never actually issues a query.

Exit code 0 = all boundaries honored (green). Exit code 1 = a violation (red),
so it can gate a CI/CD pipeline the way an architecture test fails a build.

Usage:
  python3 check_data_boundaries.py
  NAMESPACE=sysops-d python3 check_data_boundaries.py    # KUBE_CONTEXT overrides the current context
"""
import json
import os
import re
import subprocess
import sys

# --- Model derived from the ADL (adl/actual/sysops-static-quantum.adl) ---
DOMAIN_SERVICES = {
    "customer":  ["registration-service", "profile-service", "ticket-creation-service"],
    "ticketing": ["assignment-service", "notification-service", "ticket-completion-service"],
}
DOMAIN_DB = {"customer": "customer-db", "ticketing": "ticketing-db"}
DATABASES = set(DOMAIN_DB.values())  # the two governed domain databases
SERVICE_DOMAIN = {svc: dom for dom, svcs in DOMAIN_SERVICES.items() for svc in svcs}

CONTEXT = os.environ.get("KUBE_CONTEXT", "")  # empty means the current kubectl context
NAMESPACE = os.environ.get("NAMESPACE", "sysops-d")

# a governed DB host appears either inside a jdbc/postgres URL or as a bare host env value
PG_HOST_RE = re.compile(r"postgres(?:ql)?://(?:[^@/]*@)?([a-zA-Z0-9._-]+)")


def kubectl_json(*args):
    out = subprocess.check_output(
        ["kubectl", *(["--context", CONTEXT] if CONTEXT else []), "-n", NAMESPACE, *args]
    )
    return json.loads(out)


def db_hosts_for_deployment(dep):
    """The set of GOVERNED database hostnames this Deployment is configured to reach."""
    hosts = set()
    spec = dep["spec"]["template"]["spec"]
    for c in spec.get("containers", []) + spec.get("initContainers", []):
        for e in c.get("env", []):
            val = e.get("value", "") or ""
            for m in PG_HOST_RE.findall(val):
                if m in DATABASES:
                    hosts.add(m)
            if val in DATABASES:  # e.g. DB_HOST=customer-db
                hosts.add(val)
    return hosts


def main():
    items = kubectl_json("get", "deploy", "-o", "json")["items"]
    deployments = {d["metadata"]["name"]: d for d in items}

    violations = []
    checked = 0
    print(f"Static data-boundary check  (context={CONTEXT or 'current'}, namespace={NAMESPACE})\n")
    for svc, domain in SERVICE_DOMAIN.items():
        dep = deployments.get(svc)
        if dep is None:
            print(f"  ?  {svc}: no Deployment found (skipped)")
            continue
        checked += 1
        allowed = DOMAIN_DB[domain]
        hosts = db_hosts_for_deployment(dep)
        foreign = hosts - {allowed}
        if foreign:
            for fdb in sorted(foreign):
                violations.append((svc, domain, fdb, allowed))
                print(f"  X  {svc} ({domain} domain) is wired to {fdb} "
                      f"- it may only use {allowed}")
        else:
            used = ", ".join(sorted(hosts)) or "(no governed DB detected)"
            print(f"  OK {svc} ({domain} domain) -> {used}")

    print()
    if violations:
        print(f"FAIL: {len(violations)} data-boundary violation(s) across {checked} services.")
        print("  ASSERT(Customer Database is only accessed by Customer Domain Services)")
        print("  ASSERT(Ticketing Database is only accessed by Ticketing Domain Services)")
        print("  -> VIOLATED.")
        sys.exit(1)
    print(f"PASS: all {checked} services are wired to only their own domain database.")
    sys.exit(0)


if __name__ == "__main__":
    main()
