"""Traces through OpenTelemetry: one span for each job and for each model call.

Nothing is sent unless OTEL_EXPORTER_OTLP_ENDPOINT is set. Never put private data, secrets
or source text in a span.
"""

from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, StatusCode
from procrastinate import JobContext
from procrastinate.worker import Worker
from pydantic import HttpUrl


def configure_tracing(service: str, endpoint: HttpUrl | None) -> None:
    if endpoint is None:
        return
    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: service}))
    exporter = OTLPSpanExporter(endpoint=f"{str(endpoint).rstrip('/')}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)


@contextmanager
def traced(name: str, attributes: Mapping[str, str | int]) -> Iterator[Span]:
    """A span around a block. An error is recorded by its type only, since its message can
    hold private data, for example the values of a failed database query."""
    with trace.get_tracer("signalmind").start_as_current_span(
        name, attributes=attributes, record_exception=False, set_status_on_exception=False
    ) as span:
        try:
            yield span
        except BaseException as error:
            span.set_status(StatusCode.ERROR, type(error).__name__)
            raise


async def trace_job(
    call_next: Callable[[], Awaitable[Any]], context: JobContext, _worker: Worker
) -> Any:
    """Worker middleware: every model call in a job belongs to the job's trace."""
    job = context.job
    with traced(f"job {job.task_name}", {"signalmind.job_id": job.id or 0, "queue": job.queue}):
        return await call_next()
