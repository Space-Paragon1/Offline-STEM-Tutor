"""OpenTelemetry traces that never leave the computer.

Each answer is one trace: which tool was tried, what was retrieved, the exact prompt
and how fast the model was. The newest traces are kept in memory, shown in the app's
"How this was answered" panel, and gone when the backend stops. The tracer provider
here has no exporter and isn't registered globally, so ``OTEL_*`` variables can't
make it send anything.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from opentelemetry import trace as otel
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.trace import Span

MAX_TRACES = 50


@dataclass
class SpanRecord:
    name: str
    start_ms: float  # since the start of the trace
    duration_ms: float
    attributes: dict[str, Any]


@dataclass
class TraceRecord:
    id: str
    started_at: float  # Unix time, seconds
    duration_ms: float
    attributes: dict[str, Any]
    spans: list[SpanRecord] = field(default_factory=list)


class _Recorder(SpanProcessor):
    """Collects finished spans, and turns them into a record when the root ends."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.lock = threading.Lock()
        self.open: dict[int, list[ReadableSpan]] = {}
        self.traces: OrderedDict[str, TraceRecord] = OrderedDict()

    def on_end(self, span: ReadableSpan) -> None:
        trace_id = span.get_span_context().trace_id  # type: ignore[union-attr]
        with self.lock:
            if span.parent is not None:
                self.open.setdefault(trace_id, []).append(span)
                return
            origin = span.start_time or 0
            record = TraceRecord(
                id=format(trace_id, "032x"),
                started_at=origin / 1e9,
                duration_ms=_ms(origin, span.end_time),
                attributes=dict(span.attributes or {}),
                spans=[
                    SpanRecord(
                        s.name,
                        _ms(origin, s.start_time),
                        _ms(s.start_time, s.end_time),
                        dict(s.attributes or {}),
                    )
                    for s in sorted(self.open.pop(trace_id, []), key=lambda s: s.start_time or 0)
                ],
            )
            self.traces[record.id] = record
            while len(self.traces) > self.limit:
                self.traces.popitem(last=False)


def _ms(start: int | None, end: int | None) -> float:
    return round(((end or 0) - (start or 0)) / 1e6, 2)


class ActiveTrace:
    """One answer being traced. Parents are passed explicitly rather than through the
    current context, because a streamed answer is a generator that may resume elsewhere."""

    def __init__(self, tracer: otel.Tracer, name: str, recording: bool) -> None:
        self._tracer = tracer
        self._root = tracer.start_span(name)
        self._context = otel.set_span_in_context(self._root)
        self.id = format(self._root.get_span_context().trace_id, "032x") if recording else None

    def set(self, **attributes: Any) -> None:
        self._root.set_attributes(attributes)

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Generator[Span, None, None]:
        span = self._tracer.start_span(name, context=self._context, attributes=attributes)
        try:
            yield span
        finally:
            span.end()

    def end(self) -> None:
        self._root.end()


class Tracing:
    def __init__(self, enabled: bool = True, limit: int = MAX_TRACES) -> None:
        self.enabled = enabled
        self._recorder = _Recorder(limit)
        self._tracer: otel.Tracer = otel.NoOpTracer()
        if enabled:
            provider = TracerProvider(sampler=ALWAYS_ON, shutdown_on_exit=False)
            provider.add_span_processor(self._recorder)
            self._tracer = provider.get_tracer("stem_tutor")

    def start(self, name: str) -> ActiveTrace:
        return ActiveTrace(self._tracer, name, self.enabled)

    def get(self, trace_id: str) -> TraceRecord | None:
        with self._recorder.lock:
            return self._recorder.traces.get(trace_id)

    def recent(self) -> list[TraceRecord]:
        """Newest first."""
        with self._recorder.lock:
            return list(reversed(self._recorder.traces.values()))


class Stopwatch:
    """Time to first token and generation speed for one model call."""

    def __init__(self) -> None:
        self._start = time.perf_counter()
        self._first: float | None = None
        self._last = self._start
        self.pieces = 0

    def tick(self) -> None:
        self._last = time.perf_counter()
        if self._first is None:
            self._first = self._last
        self.pieces += 1

    @property
    def first_ms(self) -> float | None:
        return None if self._first is None else round((self._first - self._start) * 1000, 1)

    @property
    def per_second(self) -> float | None:
        """Pieces per second after the first one, which waits for the prompt to be read.

        llama.cpp and Ollama stream one token per piece.
        """
        if self._first is None or self.pieces < 2 or self._last <= self._first:
            return None
        return round((self.pieces - 1) / (self._last - self._first), 1)
