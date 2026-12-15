"""Metrics and traces for a Customer domain FastAPI service.

Metrics: a prometheus_client Histogram named http_server_requests_seconds, labeled method, uri
(the route template) and status, so one PromQL query covers the Python and the Java services.
Exposed at /actuator/prometheus like the Java actuator.

Traces: the OpenTelemetry SDK, exporting OTLP/HTTP to OTEL_EXPORTER_OTLP_ENDPOINT (the SDK appends
/v1/traces) under OTEL_SERVICE_NAME. When the variable is unset nothing is exported. Requests to
/actuator/* are neither traced nor measured: they are probe traffic."""

import logging
import os
import time

from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.pika import PikaInstrumentor
from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, Histogram, generate_latest

log = logging.getLogger(__name__)

ACTUATOR_PREFIX = "/actuator"

REQUEST_LATENCY = Histogram(
    "http_server_requests_seconds",
    "HTTP server request latency in seconds",
    ["method", "uri", "status"],
)


def setup_tracing(service_name: str) -> None:
    """Install a TracerProvider; add the OTLP exporter only when an endpoint is configured."""
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        log.info("Tracing: exporting OTLP/HTTP to %s as %s", endpoint, service_name)
    else:
        log.info("Tracing: OTEL_EXPORTER_OTLP_ENDPOINT unset, spans are not exported")
    trace.set_tracer_provider(provider)
    PsycopgInstrumentor().instrument()
    # Injects the W3C traceparent into every published message's headers, so the Java consumer
    # continues this trace instead of starting its own.
    PikaInstrumentor().instrument()


def instrument(app: FastAPI) -> None:
    """Wire the latency histogram, the actuator endpoints and FastAPI tracing onto an app."""

    @app.middleware("http")
    async def record_latency(request: Request, call_next):
        if request.url.path.startswith(ACTUATOR_PREFIX):
            return await call_next(request)
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            uri = getattr(route, "path", None) or "UNKNOWN"
            REQUEST_LATENCY.labels(request.method, uri, str(status)).observe(time.perf_counter() - started)

    @app.get(f"{ACTUATOR_PREFIX}/prometheus", include_in_schema=False)
    def prometheus() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    FastAPIInstrumentor.instrument_app(app, excluded_urls="actuator")
