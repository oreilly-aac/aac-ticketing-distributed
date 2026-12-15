#!/usr/bin/env python3
"""sysops-fitness: an MCP server that gives an AI agent eyes on the RUNNING Sysops Squad D.

The agent is the fitness function. It reads an ADL, calls these tools to observe reality, and
judges whether reality honours the architecture. Every tool returns RAW observed facts and makes
no judgement of its own. Nothing here mutates the system.

Standard library only. Speaks MCP (JSON-RPC 2.0 over stdio, newline-delimited) directly.
Observes the cluster with `kubectl` (get, and exec into pods to run psql and the broker's admin
CLI / management API), the runtime-flow backend (the `hubble` CLI or Istio telemetry in
Prometheus over urllib), and the Tempo query API over urllib.

Configuration (environment, all optional):

  KUBE_CONTEXT           kubectl context (default: the current context)
  NAMESPACE              namespace of the app (default sysops-d)
  BROKER_DEPLOYMENT      the broker's Deployment name (default rabbitmq)
  BROKER_CONTAINER       the broker container in that pod (default rabbitmq)
  BROKER_MGMT_PORT       RabbitMQ management port inside the pod (default 15672)
  BROKER_CREDENTIALS_SECRET  Secret holding username/password (default rabbitmq-credentials)
  FLOW_SOURCE            hubble or istio (default istio)
  HUBBLE_SERVER          hubble relay address for `hubble --server` (default localhost:4245)
  HUBBLE_LAST            how many recent flows to read from hubble (default 2000)
  PROM_URL               Prometheus base URL (default http://localhost:9090)
  TEMPO_URL              Tempo base URL, the query API on port 3200 (default http://localhost:3200)
  METRIC_NAME            latency histogram base name (default http_server_requests_seconds)
  SERVICE_LABEL          metric label naming the service (default service)
  LATENCY_WINDOW         PromQL range used by EVERY rate() in this file (default 5m).
                         Tuning rule: a Prometheus rate() needs at least four samples in its
                         range, so the window must be at least four times the scrape interval,
                         which the chart sets to 15s by default and exposes as
                         global.observability.scrapeInterval. 1m is therefore the practical
                         floor and the right setting for a short demo run on kind or minikube,
                         where the traffic you generate by hand is minutes old at most; below it
                         the percentiles go empty or NaN, which reads like a broken tool. A
                         shorter window costs Prometheus nothing (it evaluates fewer samples,
                         not more), so the trade is freshness against having enough samples to
                         be meaningful, never speed.
  TRACE_LOOKBACK         seconds of history Tempo searches cover (default 3600)
  CUSTOMER_DB_DEPLOYMENT, CUSTOMER_DB_NAME, CUSTOMER_DB_USER      (customer-db, customer, customer)
  TICKETING_DB_DEPLOYMENT, TICKETING_DB_NAME, TICKETING_DB_USER   (ticketing-db, ticketing, ticketing)
  TICKET_TABLE, TICKET_KEY_COLUMN   (tickets, ticket_key) the same in both domains
  DIFF_CAP               max ticket keys listed per direction by get_ticket_key_diff (default 50)

CLI mode, for exercising a tool without an agent:

  python3 sysops_mcp_server.py list
  python3 sysops_mcp_server.py call get_service_db_config
  python3 sysops_mcp_server.py call get_service_latency service=assignment-service
  python3 sysops_mcp_server.py call get_ticket_key_hash '{"domain": "customer"}'
"""

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SERVER_NAME = "sysops-fitness"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSION = "2025-06-18"

# ----------------------------------------------------------------------------- configuration

CONFIG = {
    "KUBE_CONTEXT": os.environ.get("KUBE_CONTEXT", ""),
    "NAMESPACE": os.environ.get("NAMESPACE", "sysops-d"),
    "BROKER_DEPLOYMENT": os.environ.get("BROKER_DEPLOYMENT", "rabbitmq"),
    "BROKER_CONTAINER": os.environ.get("BROKER_CONTAINER", "rabbitmq"),
    "BROKER_MGMT_PORT": os.environ.get("BROKER_MGMT_PORT", "15672"),
    "BROKER_CREDENTIALS_SECRET": os.environ.get("BROKER_CREDENTIALS_SECRET", "rabbitmq-credentials"),
    "FLOW_SOURCE": os.environ.get("FLOW_SOURCE", "istio").lower(),
    "HUBBLE_SERVER": os.environ.get("HUBBLE_SERVER", "localhost:4245"),
    "HUBBLE_LAST": os.environ.get("HUBBLE_LAST", "2000"),
    "PROM_URL": os.environ.get("PROM_URL", "http://localhost:9090").rstrip("/"),
    "TEMPO_URL": os.environ.get("TEMPO_URL", "http://localhost:3200").rstrip("/"),
    "METRIC_NAME": os.environ.get("METRIC_NAME", "http_server_requests_seconds"),
    "SERVICE_LABEL": os.environ.get("SERVICE_LABEL", "service"),
    "LATENCY_WINDOW": os.environ.get("LATENCY_WINDOW", "5m"),
    "TRACE_LOOKBACK": os.environ.get("TRACE_LOOKBACK", "3600"),
    "CUSTOMER_DB_DEPLOYMENT": os.environ.get("CUSTOMER_DB_DEPLOYMENT", "customer-db"),
    "CUSTOMER_DB_NAME": os.environ.get("CUSTOMER_DB_NAME", "customer"),
    "CUSTOMER_DB_USER": os.environ.get("CUSTOMER_DB_USER", "customer"),
    "TICKETING_DB_DEPLOYMENT": os.environ.get("TICKETING_DB_DEPLOYMENT", "ticketing-db"),
    "TICKETING_DB_NAME": os.environ.get("TICKETING_DB_NAME", "ticketing"),
    "TICKETING_DB_USER": os.environ.get("TICKETING_DB_USER", "ticketing"),
    "TICKET_TABLE": os.environ.get("TICKET_TABLE", "tickets"),
    "TICKET_KEY_COLUMN": os.environ.get("TICKET_KEY_COLUMN", "ticket_key"),
    "DIFF_CAP": int(os.environ.get("DIFF_CAP", "50")),
}

WINDOW_PATTERN = re.compile(r"^\d+[smhd]$")


class ToolError(Exception):
    """A tool could not observe what it was asked to observe."""


def latency_window() -> str:
    """The one PromQL range every rate() in this file uses, validated before it touches a query."""
    window = CONFIG["LATENCY_WINDOW"].strip()
    if not WINDOW_PATTERN.match(window):
        raise ToolError(
            f"LATENCY_WINDOW={window!r} is malformed: it must be digits followed by s, m, h or d "
            "(for example 1m or 5m)."
        )
    return window


# ----------------------------------------------------------------------------- pure parsers
# These are the functions that silently drift; mcp-tools/test_flows.py covers them offline.

def resolve_db_host(url: str) -> str:
    """Reduce a database URL to its bare host.

    Accepts jdbc:postgresql://host:5432/db, postgresql://user:pass@host:5432/db,
    postgres://host/db and friends. Strips the jdbc: prefix, the credentials, the port,
    the path and the query string."""
    if not url:
        return ""
    value = url.strip()
    if value.lower().startswith("jdbc:"):
        value = value[len("jdbc:"):]
    if "://" in value:
        value = value.split("://", 1)[1]
    value = value.split("/", 1)[0].split("?", 1)[0]
    if "@" in value:
        value = value.rsplit("@", 1)[1]
    if value.startswith("["):  # IPv6 literal
        return value.split("]", 1)[0].lstrip("[")
    return value.split(":", 1)[0]


def parse_db_url(url: str) -> dict:
    """Host, port and database name of a DB_URL-style value (credentials dropped)."""
    host = resolve_db_host(url)
    value = url.strip()
    if value.lower().startswith("jdbc:"):
        value = value[len("jdbc:"):]
    rest = value.split("://", 1)[1] if "://" in value else value
    authority, _, path = rest.partition("/")
    if "@" in authority:
        authority = authority.rsplit("@", 1)[1]
    port = ""
    if not authority.startswith("[") and ":" in authority:
        port = authority.split(":", 1)[1]
    database = path.split("?", 1)[0]
    return {"host": host, "port": port or "5432", "database": database}


def _label_value(labels, key: str) -> str:
    """Find `key=value` in a Hubble label list (entries look like `k8s:app.kubernetes.io/name=x`)."""
    for label in labels or []:
        text = label.split(":", 1)[1] if label.startswith("k8s:") else label
        if text.startswith(key + "="):
            return text[len(key) + 1:]
    return ""


def _hubble_identity(endpoint: dict) -> str:
    """The workload name of a Hubble flow endpoint: the app label, else the pod's name."""
    if not endpoint:
        return "unknown"
    labels = endpoint.get("labels") or []
    for key in ("app.kubernetes.io/name", "app", "k8s-app"):
        found = _label_value(labels, key)
        if found:
            return found
    if endpoint.get("pod_name"):
        return endpoint["pod_name"]
    if endpoint.get("namespace") is None and endpoint.get("identity") is not None:
        return f"identity-{endpoint['identity']}"
    return "unknown"


def parse_hubble_flows(payload) -> list:
    """Reduce a Hubble flow payload to a normalized edge list.

    `payload` is the output of `hubble observe -o json`: a newline-delimited string, or an
    already-decoded list of flow objects (each either the flow itself or a {"flow": {...}}
    wrapper). Returns one edge per (source, destination, port, verdict) with a count, where the
    destination is the workload's app label or, failing that, the service name Hubble resolved."""
    flows = []
    if isinstance(payload, str):
        for line in payload.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                flows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    else:
        flows = list(payload or [])

    edges = {}
    for item in flows:
        flow = item.get("flow", item) if isinstance(item, dict) else None
        if not flow or not isinstance(flow, dict):
            continue
        l4 = flow.get("l4") or {}
        tcp = l4.get("TCP") or {}
        port = tcp.get("destination_port")
        if port is None:
            continue
        source = _hubble_identity(flow.get("source") or {})
        destination = _hubble_identity(flow.get("destination") or {})
        if destination == "unknown" and flow.get("destination_names"):
            destination = flow["destination_names"][0].split(".")[0]
        verdict = flow.get("verdict") or "UNKNOWN"
        key = (source, destination, int(port), verdict)
        edges[key] = edges.get(key, 0) + 1
    return [
        {"source": s, "destination": d, "port": p, "verdict": v, "count": c}
        for (s, d, p, v), c in sorted(edges.items())
    ]


def parse_istio_edges(prom_payload, destination_label: str = "destination_workload") -> list:
    """Reduce a Prometheus query result over Istio telemetry to a normalized edge list.

    `prom_payload` is the JSON of /api/v1/query (a dict, or its string form) for a query like
    sum by (source_workload, destination_workload) (istio_requests_total{...}). Istio has no
    drop verdict, so every edge is reported as OBSERVED with the counter value as its count."""
    if isinstance(prom_payload, str):
        prom_payload = json.loads(prom_payload)
    data = (prom_payload or {}).get("data") or {}
    edges = []
    for series in data.get("result") or []:
        metric = series.get("metric") or {}
        value = series.get("value") or [None, "0"]
        try:
            count = float(value[1])
        except (TypeError, ValueError):
            count = 0.0
        edges.append({
            "source": metric.get("source_workload", "unknown"),
            "destination": metric.get(destination_label, metric.get("destination_service_name", "unknown")),
            "port": None,
            "verdict": "OBSERVED",
            "count": count,
        })
    return sorted(edges, key=lambda e: (e["source"], e["destination"]))


# ----------------------------------------------------------------------------- observers

def run(cmd: list, timeout: int = 60, input_text: str = None) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input_text)
    except FileNotFoundError:
        raise ToolError(f"{cmd[0]} is not installed or not on PATH")
    except subprocess.TimeoutExpired:
        raise ToolError(f"{' '.join(cmd[:3])} timed out after {timeout}s")
    if proc.returncode != 0:
        raise ToolError(f"{' '.join(cmd[:4])} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc.stdout


def kubectl(*args: str, timeout: int = 60) -> str:
    cmd = ["kubectl"]
    if CONFIG["KUBE_CONTEXT"]:
        cmd += ["--context", CONFIG["KUBE_CONTEXT"]]
    cmd += ["-n", CONFIG["NAMESPACE"], *args]
    return run(cmd, timeout=timeout)


def http_get_json(url: str, timeout: int = 20):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        raise ToolError(f"HTTP {exc.code} from {url}: {body}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ToolError(f"cannot reach {url}: {exc}")


def prom_query(expr: str) -> dict:
    url = f"{CONFIG['PROM_URL']}/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    payload = http_get_json(url)
    if payload.get("status") != "success":
        raise ToolError(f"Prometheus rejected the query: {payload.get('error', payload)}")
    return payload


def prom_scalar(expr: str):
    """First sample value of an instant query as float, or None when there is no series / NaN."""
    result = prom_query(expr)["data"].get("result") or []
    if not result:
        return None
    try:
        value = float(result[0]["value"][1])
    except (KeyError, TypeError, ValueError):
        return None
    if value != value:  # NaN
        return None
    return value


def deployments() -> list:
    return json.loads(kubectl("get", "deployments", "-o", "json")).get("items", [])


def deployment_env(deploy: dict) -> dict:
    """Plain-valued env vars of the first container, plus the names of indirect ones."""
    containers = deploy.get("spec", {}).get("template", {}).get("spec", {}).get("containers", [])
    values, indirect = {}, []
    for container in containers[:1]:
        for env in container.get("env", []) or []:
            if "value" in env:
                values[env["name"]] = env["value"]
            else:
                indirect.append(env["name"])
    return {"values": values, "indirect": indirect}


def app_services() -> dict:
    """Deployments that publish DB_URL, mapped to their parsed database config."""
    found = {}
    for deploy in deployments():
        name = deploy["metadata"]["name"]
        env = deployment_env(deploy)
        url = env["values"].get("DB_URL")
        if url:
            info = parse_db_url(url)
            info["url"] = url
            info["labels"] = deploy["metadata"].get("labels", {})
            found[name] = info
    return found


def broker_pod_exec(*args: str) -> str:
    return kubectl("exec", f"deploy/{CONFIG['BROKER_DEPLOYMENT']}", "-c", CONFIG["BROKER_CONTAINER"], "--", *args)


def broker_credentials() -> tuple:
    user = os.environ.get("BROKER_USER")
    password = os.environ.get("BROKER_PASSWORD")
    if user and password:
        return user, password
    secret = json.loads(kubectl("get", "secret", CONFIG["BROKER_CREDENTIALS_SECRET"], "-o", "json"))
    data = secret.get("data", {})
    return (base64.b64decode(data.get("username", "")).decode(), base64.b64decode(data.get("password", "")).decode())


def broker_api(path: str):
    """A RabbitMQ management API call made from inside the broker pod (loopback, no exposure)."""
    user, password = broker_credentials()
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    url = f"http://127.0.0.1:{CONFIG['BROKER_MGMT_PORT']}{path}"
    out = broker_pod_exec("wget", "-qO-", "--header", f"Authorization: Basic {token}", url)
    return json.loads(out)


def rabbitmqctl_table(*columns: str, subcommand: str) -> list:
    """Rows of `rabbitmqctl -q <subcommand> <columns>` as dicts (tab-separated output)."""
    out = broker_pod_exec("rabbitmqctl", "-q", subcommand, *columns)
    rows = []
    for line in out.splitlines():
        parts = line.rstrip("\n").split("\t")
        if not line.strip() or parts[0] == columns[0]:
            continue
        rows.append(dict(zip(columns, parts)))
    return rows


def psql_keys(domain: str) -> tuple:
    key = domain.upper()
    if key not in ("CUSTOMER", "TICKETING"):
        raise ToolError("domain must be 'customer' or 'ticketing'")
    deploy = CONFIG[f"{key}_DB_DEPLOYMENT"]
    database = CONFIG[f"{key}_DB_NAME"]
    user = CONFIG[f"{key}_DB_USER"]
    sql = f"SELECT {CONFIG['TICKET_KEY_COLUMN']} FROM {CONFIG['TICKET_TABLE']} ORDER BY 1"
    out = kubectl("exec", f"deploy/{deploy}", "-c", "postgres", "--", "psql", "-U", user, "-d", database,
                  "-At", "-c", sql)
    keys = sorted({line.strip() for line in out.splitlines() if line.strip()})
    return keys, {"deployment": deploy, "database": database, "user": user}


def tempo_search(traceql: str, limit: int) -> list:
    now = int(time.time())
    params = {"q": traceql, "start": now - int(CONFIG["TRACE_LOOKBACK"]), "end": now, "limit": limit}
    payload = http_get_json(f"{CONFIG['TEMPO_URL']}/api/search?" + urllib.parse.urlencode(params))
    return payload.get("traces") or []


def tempo_service_names() -> list:
    try:
        payload = http_get_json(f"{CONFIG['TEMPO_URL']}/api/search/tag/service.name/values")
        return sorted(payload.get("tagValues") or [])
    except ToolError:
        return []


def tempo_trace(trace_id: str) -> dict:
    return http_get_json(f"{CONFIG['TEMPO_URL']}/api/traces/{urllib.parse.quote(trace_id)}")


def _attr_value(attribute: dict):
    value = attribute.get("value", {})
    for key in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if key in value:
            return value[key]
    return None


def flatten_trace(trace: dict) -> list:
    """Every span of an OTLP JSON trace, ordered by start time, with service, parent and offsets."""
    spans = []
    for batch in trace.get("batches") or []:
        resource_attrs = {a["key"]: _attr_value(a) for a in (batch.get("resource") or {}).get("attributes") or []}
        service = resource_attrs.get("service.name", "unknown")
        for scope in batch.get("scopeSpans") or []:
            for span in scope.get("spans") or []:
                start = int(span.get("startTimeUnixNano", 0))
                end = int(span.get("endTimeUnixNano", start))
                attrs = {a["key"]: _attr_value(a) for a in span.get("attributes") or []}
                spans.append({
                    "service": service,
                    "name": span.get("name"),
                    "span_id": span.get("spanId"),
                    "parent_span_id": span.get("parentSpanId") or None,
                    "kind": span.get("kind"),
                    "start_unix_nano": start,
                    "duration_ms": round((end - start) / 1e6, 3),
                    "messaging_destination": attrs.get("messaging.destination.name")
                    or attrs.get("messaging.rabbitmq.destination.routing_key"),
                })
    spans.sort(key=lambda s: s["start_unix_nano"])
    if spans:
        origin = spans[0]["start_unix_nano"]
        for span in spans:
            span["start_offset_ms"] = round((span["start_unix_nano"] - origin) / 1e6, 3)
    return spans


def trace_hops(spans: list) -> list:
    """Per-hop timing: each consumer span paired with its producer parent in another service."""
    by_id = {s["span_id"]: s for s in spans}
    hops = []
    for span in spans:
        parent = by_id.get(span["parent_span_id"] or "")
        if not parent or parent["service"] == span["service"]:
            continue
        hops.append({
            "from_service": parent["service"],
            "from_span": parent["name"],
            "to_service": span["service"],
            "to_span": span["name"],
            "channel": span.get("messaging_destination") or parent.get("messaging_destination"),
            "gap_ms": round((span["start_unix_nano"] - parent["start_unix_nano"]) / 1e6, 3),
        })
    return hops


# ----------------------------------------------------------------------------- the tools

def tool_get_service_db_config(_args: dict) -> dict:
    """The database each service is CONFIGURED to reach, from its Deployment's uniform DB_URL."""
    lines, services, without = [], {}, []
    for deploy in deployments():
        name = deploy["metadata"]["name"]
        env = deployment_env(deploy)
        url = env["values"].get("DB_URL")
        if url:
            info = parse_db_url(url)
            labels = deploy["metadata"].get("labels", {})
            services[name] = {
                "database_host": info["host"],
                "database_name": info["database"],
                "db_url": url,
                "domain_label": labels.get("sysops.dijure.com/domain"),
                "quantum_label": labels.get("sysops.dijure.com/quantum"),
                "language_label": labels.get("sysops.dijure.com/language"),
            }
            lines.append(f"{name} -> {info['host']} (database {info['database']})")
        elif "DB_URL" in env["indirect"]:
            without.append(f"{name}: DB_URL is set indirectly (valueFrom), not readable here")
        else:
            without.append(name)
    warnings = []
    if not services:
        warnings.append(f"no Deployment in namespace {CONFIG['NAMESPACE']} publishes a DB_URL env var; "
                        "a fitness function that finds no services is a defect, not a pass")
    return {"namespace": CONFIG["NAMESPACE"], "lines": lines, "services": services,
            "deployments_without_db_url": without, "warnings": warnings}


def tool_get_db_connections(_args: dict) -> dict:
    """Service-to-database connections actually OBSERVED at runtime."""
    services = app_services()
    db_hosts = sorted({info["host"] for info in services.values()})
    warnings, edges = [], []
    source = CONFIG["FLOW_SOURCE"]
    if source == "hubble":
        raw = run(["hubble", "--server", CONFIG["HUBBLE_SERVER"], "observe", "--namespace", CONFIG["NAMESPACE"],
                   "--protocol", "tcp", "--verdict", "FORWARDED", "--verdict", "DROPPED",
                   "--last", CONFIG["HUBBLE_LAST"], "-o", "json"], timeout=90)
        all_edges = parse_hubble_flows(raw)
        edges = [e for e in all_edges if e["destination"] in db_hosts or e["port"] == 5432]
        if not all_edges:
            warnings.append(f"BLIND: hubble returned no flows for namespace {CONFIG['NAMESPACE']}")
        note = "Cilium/Hubble eBPF flows with their verdict (FORWARDED or DROPPED)."
    elif source == "istio":
        expr = (f'sum by (source_workload, destination_service_name) '
                f'(istio_tcp_connections_opened_total{{source_workload_namespace="{CONFIG["NAMESPACE"]}", '
                f'reporter="source"}})')
        all_edges = parse_istio_edges(prom_query(expr), "destination_service_name")
        edges = [e for e in all_edges if e["destination"] in db_hosts]
        if not all_edges:
            warnings.append(f"BLIND: Prometheus answered but holds no istio_tcp_connections_opened_total "
                            f"series for namespace {CONFIG['NAMESPACE']}; is the istio-proxy PodMonitor scraping?")
        note = ("Istio TCP telemetry (istio_tcp_connections_opened_total, reporter=source) read from "
                "Prometheus. This counter is CUMULATIVE since the sidecars started: a connection that "
                "was opened once stays in this view until the pod restarts, and there is no drop verdict.")
    else:
        raise ToolError(f"FLOW_SOURCE={source!r} must be 'hubble' or 'istio'")
    lines = [f"{e['source']} -> {e['destination']} [{e['verdict']}, count {e['count']:g}]" for e in edges]
    return {"flow_source": source, "namespace": CONFIG["NAMESPACE"], "database_hosts": db_hosts,
            "lines": lines, "edges": edges, "note": note, "warnings": warnings}


def tool_get_queue_depth(_args: dict) -> dict:
    """Messages still sitting in the broker's queues; 0 means the broker is quiescent."""
    rows = rabbitmqctl_table("name", "messages", "consumers", subcommand="list_queues")
    queues = []
    total = 0
    for row in rows:
        try:
            messages = int(row.get("messages", "0"))
            consumers = int(row.get("consumers", "0"))
        except ValueError:
            continue
        total += messages
        queues.append({"queue": row["name"], "messages": messages, "consumers": consumers})
    return {"broker": CONFIG["BROKER_DEPLOYMENT"], "queues": queues, "total_messages": total,
            "quiescent": total == 0}


def tool_get_ticket_key_hash(args: dict) -> dict:
    """md5 of the SET of ticket keys held by one domain's database."""
    domain = str(args.get("domain", "")).lower()
    keys, where = psql_keys(domain)
    digest = hashlib.md5("\n".join(keys).encode("utf-8")).hexdigest()
    return {"domain": domain, **where, "table": CONFIG["TICKET_TABLE"], "count": len(keys), "md5": digest}


def tool_get_ticket_key_diff(_args: dict) -> dict:
    """Ticket keys present in one domain's database but not the other, both directions."""
    customer, cwhere = psql_keys("customer")
    ticketing, twhere = psql_keys("ticketing")
    only_customer = sorted(set(customer) - set(ticketing))
    only_ticketing = sorted(set(ticketing) - set(customer))
    cap = CONFIG["DIFF_CAP"]
    return {
        "customer": {**cwhere, "count": len(customer)},
        "ticketing": {**twhere, "count": len(ticketing)},
        "only_in_customer": only_customer[:cap],
        "only_in_customer_total": len(only_customer),
        "only_in_ticketing": only_ticketing[:cap],
        "only_in_ticketing_total": len(only_ticketing),
        "in_both": len(set(customer) & set(ticketing)),
        "list_cap": cap,
        "equal": not only_customer and not only_ticketing,
    }


def tool_get_communication_edges(_args: dict) -> dict:
    """Inter-service hops observed at runtime: async hops as broker channels with consumers and
    publishers, sync hops as direct service-to-service flows."""
    warnings = []
    services = app_services()
    service_names = set(services)

    # ---- asynchronous: the broker's queues, consumers and publishing connections ----
    async_channels, broker_publishers = [], []
    try:
        queues = broker_api("/api/queues")
        consumers = broker_api("/api/consumers")
        connections = broker_api("/api/connections")
        channels = broker_api("/api/channels")
        conn_name = {c.get("name"): (c.get("user_provided_name") or c.get("name")) for c in connections}
        consumers_by_queue = {}
        for consumer in consumers:
            queue = (consumer.get("queue") or {}).get("name")
            tag = consumer.get("consumer_tag") or ""
            conn = conn_name.get((consumer.get("channel_details") or {}).get("connection_name"), "")
            # Spring AMQP consumers are tagged "<service>.<queue>"; the connection name is the fallback.
            who = tag[: -len(queue) - 1] if queue and tag.endswith("." + queue) else conn
            consumers_by_queue.setdefault(queue, []).append(who or tag)
        for queue in queues:
            name = queue.get("name")
            async_channels.append({
                "channel": name,
                "consumers": sorted(set(consumers_by_queue.get(name, []))),
                "messages": queue.get("messages", 0),
            })
        for channel in channels:
            published = (channel.get("message_stats") or {}).get("publish") or 0
            if published:
                who = conn_name.get((channel.get("connection_details") or {}).get("name"), "")
                if who:
                    broker_publishers.append(who)
        broker_publishers = sorted(set(broker_publishers))
    except ToolError as exc:
        warnings.append(f"broker view unavailable: {exc}")

    # ---- asynchronous, refined with traces: publisher -> consumer per channel ----
    async_edges = []
    try:
        seen = set()
        for trace in tempo_search('{span.messaging.operation.type="receive" || span.messaging.operation="receive" || kind=consumer}', 10):
            spans = flatten_trace(tempo_trace(trace["traceID"]))
            for hop in trace_hops(spans):
                key = (hop["from_service"], hop["to_service"], hop["channel"])
                if key not in seen:
                    seen.add(key)
                    async_edges.append({"publisher": hop["from_service"], "consumer": hop["to_service"],
                                        "channel": hop["channel"], "kind": "asynchronous", "evidence": "trace"})
    except ToolError as exc:
        warnings.append(f"Tempo not consulted for publisher -> consumer pairs: {exc}")

    # ---- synchronous: direct service-to-service flows ----
    sync_edges, ui_edges, external_edges = [], [], []
    source = CONFIG["FLOW_SOURCE"]
    try:
        if source == "istio":
            ns = CONFIG["NAMESPACE"]
            expr = (f'sum by (source_workload, destination_workload) '
                    f'(istio_requests_total{{destination_workload_namespace="{ns}", reporter="destination"}})')
            observed = parse_istio_edges(prom_query(expr), "destination_workload")
            if not observed:
                warnings.append(f"BLIND: the flow query succeeded but Prometheus holds zero istio_requests_total "
                                f"series for namespace {ns}. This tool has NOT observed 'no synchronous edges'; "
                                "it has observed nothing at all. Check that the istio-proxy PodMonitor scrapes "
                                "(count(up{job=~\".*istio-proxy.*\"}) must be non-zero) and that the namespace "
                                "is sidecar-injected.")
            note = "Istio HTTP telemetry (istio_requests_total, reporter=destination), cumulative since the sidecars started."
        elif source == "hubble":
            raw = run(["hubble", "--server", CONFIG["HUBBLE_SERVER"], "observe", "--namespace", CONFIG["NAMESPACE"],
                       "--protocol", "tcp", "--port", "8080", "--verdict", "FORWARDED", "--verdict", "DROPPED",
                       "--last", CONFIG["HUBBLE_LAST"], "-o", "json"], timeout=90)
            observed = parse_hubble_flows(raw)
            if not observed:
                warnings.append(f"BLIND: hubble returned zero flows for namespace {CONFIG['NAMESPACE']}; "
                                "this tool has observed nothing, not 'no synchronous edges'.")
            note = "Cilium/Hubble eBPF flows on port 8080 with their verdict."
        else:
            raise ToolError(f"FLOW_SOURCE={source!r} must be 'hubble' or 'istio'")
        for edge in observed:
            src, dst = edge["source"], edge["destination"]
            record = {"from": src, "to": dst, "kind": "synchronous", "count": edge["count"], "verdict": edge["verdict"]}
            if src in service_names and dst in service_names:
                sync_edges.append(record)
            elif dst in service_names and src not in ("unknown", ""):
                ui_edges.append(record)
            else:
                external_edges.append(record)
    except ToolError as exc:
        note = ""
        warnings.append(f"BLIND: synchronous view unavailable ({exc}); this tool has observed nothing "
                        "about direct service-to-service calls.")

    lines = [f"async  {c['channel']}: consumers {', '.join(c['consumers']) or 'none'} (messages {c['messages']})"
             for c in async_channels]
    lines += [f"async  {e['publisher']} -> {e['channel']} -> {e['consumer']} (trace)" for e in async_edges]
    lines += [f"sync   {e['from']} -> {e['to']} (count {e['count']:g})" for e in sync_edges]
    return {
        "namespace": CONFIG["NAMESPACE"], "flow_source": source,
        "application_services": sorted(service_names),
        "lines": lines,
        "async_channels": async_channels,
        "broker_publishers": broker_publishers,
        "async_edges": async_edges,
        "sync_service_to_service_edges": sync_edges,
        "ui_to_service_edges": ui_edges,
        "other_edges": external_edges,
        "note": note,
        "warnings": warnings,
    }


def tool_get_service_latency(args: dict) -> dict:
    """Per-service latency percentiles and request rate from the Prometheus histogram."""
    service = str(args.get("service", "")).strip()
    if not service:
        raise ToolError("service is required, e.g. assignment-service")
    window = latency_window()
    metric, label, ns = CONFIG["METRIC_NAME"], CONFIG["SERVICE_LABEL"], CONFIG["NAMESPACE"]
    selector = f'{label}="{service}", namespace="{ns}"'
    buckets = f'sum by (le) (rate({metric}_bucket{{{selector}}}[{window}]))'
    percentiles = {}
    for name, q in (("p50", "0.50"), ("p95", "0.95"), ("p99", "0.99")):
        value = prom_scalar(f"histogram_quantile({q}, {buckets})")
        percentiles[name + "_ms"] = None if value is None else round(value * 1000, 3)
    rate = prom_scalar(f'sum(rate({metric}_count{{{selector}}}[{window}]))')
    errors = prom_scalar(f'sum(rate({metric}_count{{{selector}, status=~"5.."}}[{window}]))')
    total = prom_scalar(f'sum({metric}_count{{{selector}}})')
    warnings = []
    if total is None:
        warnings.append(f"no {metric} series carry {label}=\"{service}\" in namespace {ns}; "
                        "is the service's PodMonitor scraping?")
    elif not rate:
        warnings.append(f"no requests to {service} in the last {window}; the percentiles are empty because "
                        f"there was no traffic in the window, not because the service is fast. Generate "
                        f"traffic (scripts/walk-ticket-lifecycle.sh) or widen LATENCY_WINDOW (currently {window}).")
    return {"service": service, "window": window, "metric": metric, **percentiles,
            "request_rate_per_s": None if rate is None else round(rate, 4),
            "error_rate_per_s": None if errors is None else round(errors, 4),
            "requests_total_since_start": total, "warnings": warnings}


def tool_find_traces(args: dict) -> dict:
    """Recent traces from Tempo for a service (id, root service/span, duration)."""
    service = str(args.get("service", "")).strip()
    if not service:
        raise ToolError("service is required, e.g. ticket-creation-service")
    limit = int(args.get("limit", 10))
    span_name = str(args.get("span_name", "")).strip()
    traceql = f'{{resource.service.name="{service}"' + (f' && name="{span_name}"' if span_name else "") + "}"
    traces = []
    for trace in tempo_search(traceql, limit):
        traces.append({
            "trace_id": trace.get("traceID"),
            "root_service": trace.get("rootServiceName"),
            "root_span": trace.get("rootTraceName"),
            "duration_ms": trace.get("durationMs"),
            "start_unix_nano": trace.get("startTimeUnixNano"),
        })
    traces.sort(key=lambda t: int(t["start_unix_nano"] or 0), reverse=True)
    warnings = []
    if not traces:
        warnings.append(f"Tempo holds no traces for {service} in the last {CONFIG['TRACE_LOOKBACK']}s "
                        f"matching {traceql}")
    return {"service": service, "query": traceql, "lookback_seconds": int(CONFIG["TRACE_LOOKBACK"]),
            "traces": traces, "known_service_names": tempo_service_names(), "warnings": warnings}


def tool_get_trace_spans(args: dict) -> dict:
    """Every span of a trace, ordered, with the cross-service hops paired up."""
    trace_id = str(args.get("trace_id", "")).strip()
    if not trace_id:
        raise ToolError("trace_id is required")
    spans = flatten_trace(tempo_trace(trace_id))
    if not spans:
        raise ToolError(f"Tempo returned no spans for trace {trace_id}")
    first = spans[0]["start_unix_nano"]
    last_end = max(s["start_unix_nano"] + int(s["duration_ms"] * 1e6) for s in spans)
    return {
        "trace_id": trace_id,
        "span_count": len(spans),
        "services": sorted({s["service"] for s in spans}),
        "end_to_end_ms": round((last_end - first) / 1e6, 3),
        "hops": trace_hops(spans),
        "spans": [{k: v for k, v in s.items() if k != "start_unix_nano"} for s in spans],
    }


TOOLS = [
    {
        "name": "get_service_db_config",
        "description": "The database each service is CONFIGURED to reach: reads every Deployment's uniform "
                       "DB_URL env var and resolves it to a bare host. One 'service -> database' line per "
                       "service, plus the pod's domain/quantum/language labels as raw facts.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": tool_get_service_db_config,
    },
    {
        "name": "get_db_connections",
        "description": "Service-to-database connections actually OBSERVED at runtime: Cilium/Hubble flows "
                       "with FORWARDED/DROPPED verdicts (FLOW_SOURCE=hubble) or Istio TCP telemetry from "
                       "Prometheus, cumulative since the sidecars started and without a drop verdict "
                       "(FLOW_SOURCE=istio).",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": tool_get_db_connections,
    },
    {
        "name": "get_queue_depth",
        "description": "Messages still in the broker's queues, per queue and in total. 0 means quiescent.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": tool_get_queue_depth,
    },
    {
        "name": "get_ticket_key_hash",
        "description": "md5 of the SET of ticket keys in one domain's database ('customer' or 'ticketing'), "
                       "with the count. When the broker is drained the two domains' hashes are equal.",
        "inputSchema": {"type": "object", "properties": {"domain": {"type": "string", "enum": ["customer", "ticketing"]}},
                        "required": ["domain"]},
        "handler": tool_get_ticket_key_hash,
    },
    {
        "name": "get_ticket_key_diff",
        "description": "Ticket keys present in one domain's database but not the other, both directions, "
                       "as explicit (capped) lists with total counts.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": tool_get_ticket_key_diff,
    },
    {
        "name": "get_communication_edges",
        "description": "Inter-service hops observed at runtime: asynchronous hops as broker channels (queues "
                       "with consumers, publishers, and publisher -> consumer pairs from traces), synchronous "
                       "hops as direct service-to-service flows. A blind view (telemetry holds zero series) is "
                       "reported in warnings as 'BLIND: ...', never as an empty list.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": tool_get_communication_edges,
    },
    {
        "name": "get_service_latency",
        "description": "Per-service latency percentiles (p50/p95/p99, ms) and request rate from the "
                       "http_server_requests_seconds histogram over LATENCY_WINDOW, so 'fast' can be told "
                       "from 'no traffic'.",
        "inputSchema": {"type": "object", "properties": {"service": {"type": "string"}}, "required": ["service"]},
        "handler": tool_get_service_latency,
    },
    {
        "name": "find_traces",
        "description": "Recent traces from Tempo for a service (id, root service, root span, duration), "
                       "optionally filtered to a span name such as 'POST /tickets'. Also lists the service "
                       "names Tempo knows.",
        "inputSchema": {"type": "object",
                        "properties": {"service": {"type": "string"}, "span_name": {"type": "string"},
                                       "limit": {"type": "integer", "default": 10}},
                        "required": ["service"]},
        "handler": tool_find_traces,
    },
    {
        "name": "get_trace_spans",
        "description": "Every span in a trace, ordered by start time, with service, parent, offset and "
                       "duration, plus the cross-service hops paired producer -> consumer with their gap, so "
                       "a between-services (per-hop) latency can be read off.",
        "inputSchema": {"type": "object", "properties": {"trace_id": {"type": "string"}}, "required": ["trace_id"]},
        "handler": tool_get_trace_spans,
    },
]
TOOL_INDEX = {t["name"]: t for t in TOOLS}


def call_tool(name: str, arguments: dict) -> dict:
    tool = TOOL_INDEX.get(name)
    if tool is None:
        raise ToolError(f"unknown tool {name!r}; known tools: {', '.join(TOOL_INDEX)}")
    return tool["handler"](arguments or {})


# ----------------------------------------------------------------------------- MCP over stdio

def _reply(msg_id, result=None, error=None):
    message = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        message["error"] = error
    else:
        message["result"] = result
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def handle(message: dict):
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}
    if method == "initialize":
        _reply(msg_id, {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": "Read-only observation tools over the running Sysops Squad D. The tools return "
                            "raw facts; you are the fitness function.",
        })
    elif method == "notifications/initialized" or (method or "").startswith("notifications/"):
        return
    elif method == "ping":
        _reply(msg_id, {})
    elif method == "tools/list":
        _reply(msg_id, {"tools": [{k: t[k] for k in ("name", "description", "inputSchema")} for t in TOOLS]})
    elif method == "tools/call":
        name = params.get("name")
        try:
            result = call_tool(name, params.get("arguments") or {})
            _reply(msg_id, {"content": [{"type": "text", "text": json.dumps(result, indent=2)}], "isError": False})
        except ToolError as exc:
            _reply(msg_id, {"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True})
        except Exception as exc:  # noqa: BLE001 - report, never crash the server
            _reply(msg_id, {"content": [{"type": "text", "text": f"error: {type(exc).__name__}: {exc}"}], "isError": True})
    elif msg_id is not None:
        _reply(msg_id, error={"code": -32601, "message": f"method not found: {method}"})


def serve():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            _reply(None, error={"code": -32700, "message": "parse error"})
            continue
        handle(message)


# ----------------------------------------------------------------------------- CLI mode

def cli(argv: list) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if argv[0] == "list":
        for tool in TOOLS:
            print(f"{tool['name']}: {tool['description']}")
        return 0
    if argv[0] == "call":
        if len(argv) < 2:
            print("usage: call <tool> [key=value ...] | [json]", file=sys.stderr)
            return 2
        args = {}
        for item in argv[2:]:
            if item.startswith("{"):
                args.update(json.loads(item))
            elif "=" in item:
                key, value = item.split("=", 1)
                args[key] = value
        try:
            print(json.dumps(call_tool(argv[1], args), indent=2))
            return 0
        except ToolError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    print(f"unknown command {argv[0]!r}; try list, call, or no arguments to serve MCP over stdio", file=sys.stderr)
    return 2


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(cli(sys.argv[1:]))
    serve()
