"""Bounded in-memory telemetry for Inngest workflow runs and deferrals."""

from __future__ import annotations

import threading
import time
from typing import Any

from core.resources.usage_tracker import get_resource_tracker


class WorkflowTelemetry:
    """Tracks workflow outcomes without issuing database or Redis writes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._deferred = 0
        self._succeeded = 0
        self._last_success_at: float | None = None
        self._last_duration_ms = 0.0
        self._by_workflow: dict[str, dict[str, int]] = {}

    def _entry(self, workflow: str) -> dict[str, int]:
        return self._by_workflow.setdefault(
            workflow, {"succeeded": 0, "failed": 0, "deferred": 0, "retried": 0}
        )

    def record_deferred(self, workflow: str) -> None:
        with self._lock:
            self._deferred += 1
            self._entry(workflow)["deferred"] += 1

    def record_outcome(
        self,
        workflow: str,
        *,
        steps: int = 1,
        failed: bool = False,
        retried: bool = False,
        duration_ms: float = 0.0,
    ) -> None:
        get_resource_tracker().record_inngest_execution(
            steps=steps, failed=failed, retried=retried
        )
        with self._lock:
            entry = self._entry(workflow)
            self._last_duration_ms = max(0.0, float(duration_ms))
            if failed:
                entry["failed"] += 1
            else:
                self._succeeded += 1
                self._last_success_at = time.time()
                entry["succeeded"] += 1
            if retried:
                entry["retried"] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "succeeded": self._succeeded,
                "deferred": self._deferred,
                "last_success_at": self._last_success_at,
                "last_duration_ms": round(self._last_duration_ms, 2),
                "by_workflow": {k: dict(v) for k, v in self._by_workflow.items()},
            }


_DEFAULT_WF_TELEMETRY = WorkflowTelemetry()


def get_workflow_telemetry() -> WorkflowTelemetry:
    return _DEFAULT_WF_TELEMETRY
