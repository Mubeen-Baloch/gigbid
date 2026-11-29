"""Tracing, trace-id propagation, usage accounting and PII masking.

One trace id flows UI -> API -> graph -> MCP servers -> audit log. Spans go to an OTLP
collector (Arize Phoenix in docker compose) when OTEL_EXPORTER_OTLP_ENDPOINT is set, and
every span attribute and log line is passed through `mask_pii` first.
"""
from __future__ import annotations

import contextvars
import logging
import os
import re
import uuid
from typing import Any

trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="")

_PII = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[CARD]"),
    (re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), "[IBAN]"),
    (re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)"), "[PHONE]"),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1[TOKEN]"),
]


def mask_pii(value: Any) -> Any:
    if isinstance(value, str):
        for pat, rep in _PII:
            value = pat.sub(rep, value)
        return value
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if k.lower() in {"token", "access_token", "refresh_token", "authorization",
                                                  "password", "api_key"} else mask_pii(v)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [mask_pii(v) for v in value]
    return value


class PIIFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_pii(str(record.msg))
        if record.args:
            record.args = tuple(mask_pii(a) if isinstance(a, str) else a for a in record.args)
        record.trace_id = trace_id_var.get() or "-"
        return True


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if any(isinstance(f, PIIFilter) for h in root.handlers for f in h.filters):
        return
    h = logging.StreamHandler()
    h.addFilter(PIIFilter())
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(trace_id)s] %(name)s: %(message)s"))
    root.addHandler(h)
    root.setLevel(level)


def new_trace_id() -> str:
    return uuid.uuid4().hex


def current_trace_id() -> str:
    tid = trace_id_var.get()
    if not tid:
        tid = new_trace_id()
        trace_id_var.set(tid)
    return tid


_tracer = None


def tracer():
    """OpenTelemetry tracer; a no-op tracer when no exporter is configured."""
    global _tracer
    if _tracer is not None:
        return _tracer
    from opentelemetry import trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider

    provider = TracerProvider(resource=Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "gigbid")}))
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
        try:  # LangChain/LangGraph auto-instrumentation (tokens per LLM span)
            from openinference.instrumentation.langchain import LangChainInstrumentor
            LangChainInstrumentor().instrument(tracer_provider=provider)
        except Exception:  # pragma: no cover
            pass
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer("gigbid")
    return _tracer


def trace_url(trace_id: str) -> str | None:
    base = os.getenv("TRACE_UI_URL")  # e.g. http://localhost:6006/projects/default/traces
    return f"{base.rstrip('/')}/{trace_id}" if base else None
