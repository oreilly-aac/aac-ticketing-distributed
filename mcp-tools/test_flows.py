#!/usr/bin/env python3
"""Offline unit tests for the sysops-fitness pure parsers. No cluster, no network.

    python3 mcp-tools/test_flows.py

Covers the functions that silently drift: the Hubble flow reducer, the Istio/Prometheus reducer,
and the DB_URL resolver (jdbc:postgresql://host/... and postgresql://user:pass@host/... shapes)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sysops_mcp_server as srv  # noqa: E402


class ResolveDbHostTest(unittest.TestCase):
    def test_jdbc_url_with_port_and_db(self):
        self.assertEqual(srv.resolve_db_host("jdbc:postgresql://ticketing-db:5432/ticketing"), "ticketing-db")

    def test_plain_postgresql_url(self):
        self.assertEqual(srv.resolve_db_host("postgresql://customer-db:5432/customer"), "customer-db")

    def test_url_with_credentials(self):
        self.assertEqual(srv.resolve_db_host("postgresql://customer:s3cret@customer-db:5432/customer"), "customer-db")

    def test_url_with_credentials_containing_at_sign_in_password(self):
        self.assertEqual(srv.resolve_db_host("postgresql://u:p@ss@db.example:5432/x"), "db.example")

    def test_jdbc_url_with_credentials_and_query(self):
        self.assertEqual(srv.resolve_db_host("jdbc:postgresql://ticketing:pw@ticketing-db/ticketing?ssl=false"),
                         "ticketing-db")

    def test_postgres_scheme_without_port(self):
        self.assertEqual(srv.resolve_db_host("postgres://customer-db/customer"), "customer-db")

    def test_fully_qualified_host(self):
        self.assertEqual(srv.resolve_db_host("postgresql://customer-db.sysops-d.svc.cluster.local:5432/customer"),
                         "customer-db.sysops-d.svc.cluster.local")

    def test_ipv6_literal(self):
        self.assertEqual(srv.resolve_db_host("postgresql://[::1]:5432/customer"), "::1")

    def test_empty(self):
        self.assertEqual(srv.resolve_db_host(""), "")

    def test_parse_db_url_components(self):
        parsed = srv.parse_db_url("jdbc:postgresql://ticketing:pw@ticketing-db:5433/ticketing?ssl=false")
        self.assertEqual(parsed, {"host": "ticketing-db", "port": "5433", "database": "ticketing"})

    def test_parse_db_url_default_port(self):
        parsed = srv.parse_db_url("postgresql://customer-db/customer")
        self.assertEqual(parsed["port"], "5432")
        self.assertEqual(parsed["database"], "customer")


def hubble_flow(src_app, dst_app, port, verdict="FORWARDED", dst_names=None, src_pod=None, dst_pod=None):
    flow = {
        "flow": {
            "verdict": verdict,
            "source": {"namespace": "sysops-d", "pod_name": src_pod or f"{src_app}-abc",
                       "labels": [f"k8s:app.kubernetes.io/name={src_app}", "k8s:app.kubernetes.io/part-of=sysops-d",
                                  "k8s:io.kubernetes.pod.namespace=sysops-d"]},
            "destination": {"namespace": "sysops-d", "pod_name": dst_pod or f"{dst_app}-def",
                            "labels": [f"k8s:app.kubernetes.io/name={dst_app}"] if dst_app else []},
            "l4": {"TCP": {"source_port": 41234, "destination_port": port}},
            "traffic_direction": "EGRESS",
        }
    }
    if dst_names:
        flow["flow"]["destination_names"] = dst_names
    return flow


class ParseHubbleFlowsTest(unittest.TestCase):
    def test_reduces_repeated_flows_to_counted_edges(self):
        flows = [hubble_flow("assignment-service", "ticketing-db", 5432)] * 3 + [
            hubble_flow("registration-service", "customer-db", 5432),
        ]
        edges = srv.parse_hubble_flows(flows)
        self.assertEqual(edges, [
            {"source": "assignment-service", "destination": "ticketing-db", "port": 5432, "verdict": "FORWARDED", "count": 3},
            {"source": "registration-service", "destination": "customer-db", "port": 5432, "verdict": "FORWARDED", "count": 1},
        ])

    def test_keeps_dropped_verdict_separate(self):
        flows = [hubble_flow("assignment-service", "customer-db", 5432, verdict="DROPPED"),
                 hubble_flow("assignment-service", "customer-db", 5432, verdict="FORWARDED")]
        edges = srv.parse_hubble_flows(flows)
        self.assertEqual({e["verdict"] for e in edges}, {"DROPPED", "FORWARDED"})

    def test_accepts_newline_delimited_json_string(self):
        payload = "\n".join(json.dumps(f) for f in [hubble_flow("ticket-creation-service", "rabbitmq", 5672)] * 2)
        payload += "\nnot json\n"
        edges = srv.parse_hubble_flows(payload)
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["count"], 2)
        self.assertEqual(edges[0]["destination"], "rabbitmq")

    def test_falls_back_to_resolved_service_name_when_destination_has_no_labels(self):
        flows = [hubble_flow("profile-service", "", 5432, dst_names=["customer-db.sysops-d.svc.cluster.local"],
                             dst_pod="")]
        flows[0]["flow"]["destination"]["pod_name"] = ""
        edges = srv.parse_hubble_flows(flows)
        self.assertEqual(edges[0]["destination"], "customer-db")

    def test_skips_flows_without_tcp_port(self):
        flow = hubble_flow("a", "b", 80)
        flow["flow"]["l4"] = {"UDP": {"destination_port": 53}}
        self.assertEqual(srv.parse_hubble_flows([flow]), [])

    def test_accepts_unwrapped_flow_objects(self):
        flow = hubble_flow("a", "b", 8080)["flow"]
        edges = srv.parse_hubble_flows([flow])
        self.assertEqual(edges[0]["port"], 8080)


def prom_result(rows, dest_label="destination_workload"):
    return {"status": "success", "data": {"resultType": "vector", "result": [
        {"metric": {"source_workload": s, dest_label: d}, "value": [1700000000, str(v)]} for s, d, v in rows
    ]}}


class ParseIstioEdgesTest(unittest.TestCase):
    def test_reduces_prometheus_vector_to_edges(self):
        payload = prom_result([("customer-web", "profile-service", 4), ("assignment-service", "ticketing-db", 10)])
        edges = srv.parse_istio_edges(payload)
        self.assertEqual(edges, [
            {"source": "assignment-service", "destination": "ticketing-db", "port": None, "verdict": "OBSERVED", "count": 10.0},
            {"source": "customer-web", "destination": "profile-service", "port": None, "verdict": "OBSERVED", "count": 4.0},
        ])

    def test_uses_requested_destination_label(self):
        payload = prom_result([("notification-service", "ticketing-db", 7)], dest_label="destination_service_name")
        edges = srv.parse_istio_edges(payload, "destination_service_name")
        self.assertEqual(edges[0]["destination"], "ticketing-db")

    def test_accepts_json_string(self):
        edges = srv.parse_istio_edges(json.dumps(prom_result([("a", "b", 1)])))
        self.assertEqual(edges[0]["source"], "a")

    def test_empty_result_is_empty_list_not_error(self):
        self.assertEqual(srv.parse_istio_edges(prom_result([])), [])

    def test_unparseable_value_counts_as_zero(self):
        payload = prom_result([("a", "b", "NaN")])
        payload["data"]["result"][0]["value"][1] = "not-a-number"
        self.assertEqual(srv.parse_istio_edges(payload)[0]["count"], 0.0)


class WindowValidationTest(unittest.TestCase):
    def test_accepts_well_formed_windows(self):
        for window in ("1m", "5m", "30s", "2h", "1d"):
            srv.CONFIG["LATENCY_WINDOW"] = window
            self.assertEqual(srv.latency_window(), window)

    def test_rejects_malformed_windows(self):
        for window in ("5", "5min", "m5", "5x", "", "5m]"):
            srv.CONFIG["LATENCY_WINDOW"] = window
            with self.assertRaises(srv.ToolError):
                srv.latency_window()
        srv.CONFIG["LATENCY_WINDOW"] = "5m"


class TraceHopsTest(unittest.TestCase):
    def test_pairs_consumer_spans_with_producer_parents_across_services(self):
        spans = [
            {"service": "ticket-creation-service", "name": "POST /tickets", "span_id": "a", "parent_span_id": None,
             "start_unix_nano": 0, "duration_ms": 40.0, "messaging_destination": None},
            {"service": "ticket-creation-service", "name": "sysops.tickets send", "span_id": "b", "parent_span_id": "a",
             "start_unix_nano": 10_000_000, "duration_ms": 2.0, "messaging_destination": "ticket.created"},
            {"service": "assignment-service", "name": "ticket.created receive", "span_id": "c", "parent_span_id": "b",
             "start_unix_nano": 25_000_000, "duration_ms": 30.0, "messaging_destination": "ticket.created"},
        ]
        hops = srv.trace_hops(spans)
        self.assertEqual(len(hops), 1)
        self.assertEqual(hops[0]["from_service"], "ticket-creation-service")
        self.assertEqual(hops[0]["to_service"], "assignment-service")
        self.assertEqual(hops[0]["channel"], "ticket.created")
        self.assertEqual(hops[0]["gap_ms"], 15.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
