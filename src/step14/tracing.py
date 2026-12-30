"""Trace Step 14's own work with Future AGI's traceAI.

With FI_API_KEY and FI_SECRET_KEY set, traces go to the Future AGI dashboard.
Without them they go to the local TrajectDB, so Step 14 can be debugged with itself.
"""
import atexit
import os

from .db import URL


def start_tracing():
    from traceai_openai import OpenAIInstrumentor
    if os.environ.get("FI_API_KEY") and os.environ.get("FI_SECRET_KEY"):
        from fi_instrumentation import register
        from fi_instrumentation.fi_types import ProjectType
        provider = register(project_name="step-14", project_type=ProjectType.OBSERVE, set_global_tracer_provider=True)
    else:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        provider = TracerProvider()
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(f"{URL}/v1/traces")))
        trace.set_tracer_provider(provider)
    OpenAIInstrumentor().instrument(tracer_provider=provider)
    atexit.register(provider.shutdown)
