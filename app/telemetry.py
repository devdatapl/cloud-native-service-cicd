"""OpenTelemetry tracing setup.

Tracing switches on only when OTEL_EXPORTER_OTLP_ENDPOINT is set. The service
therefore runs locally and in unit tests without a collector, while in a
cluster the endpoint is injected through the Helm chart.
"""

import logging
import os

from fastapi import FastAPI

log = logging.getLogger(__name__)


def setup_telemetry(app: FastAPI, service_name: str, service_version: str) -> bool:
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        log.info("OTEL_EXPORTER_OTLP_ENDPOINT not set, tracing disabled")
        return False

    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": service_version,
            "deployment.environment.name": os.getenv("DEPLOY_ENV", "local"),
        }
    )
    provider = TracerProvider(resource=resource)
    # The exporter reads endpoint, headers and TLS settings from the standard OTEL_* env vars.
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,readyz,metrics")
    log.info("tracing enabled, exporting to %s", endpoint)
    return True
