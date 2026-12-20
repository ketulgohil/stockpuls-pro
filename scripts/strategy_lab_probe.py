"""Disposable local feasibility probe for Strategy Lab Phase 0."""

from decimal import Decimal, InvalidOperation
import math


def _normalized(value: object) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        normalized = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not normalized.is_finite():
        return None
    return normalized.normalize()


def final_values(rows: list[tuple[str, float, float]]) -> dict[str, float]:
    """Return each label's last readable value, omitting ambiguous latest edits."""
    by_label: dict[str, list[tuple[float, Decimal]]] = {}
    for label, seconds, value in rows:
        if not isinstance(label, str) or not label:
            continue
        if not math.isfinite(seconds):
            continue
        normalized = _normalized(value)
        if normalized is None:
            continue
        by_label.setdefault(label, []).append((float(seconds), normalized))

    result: dict[str, float] = {}
    for label, observations in by_label.items():
        latest = max(seconds for seconds, _ in observations)
        latest_values = {value for seconds, value in observations if seconds == latest}
        if len(latest_values) == 1:
            result[label] = float(next(iter(latest_values)))
    return result


def differences(actual: dict[str, float], expected: dict[str, float]) -> list[str]:
    """Return sorted expected labels that are missing or differ from actual."""
    mismatched: list[str] = []
    for label in sorted(expected):
        expected_value = _normalized(expected[label])
        actual_value = _normalized(actual.get(label)) if label in actual else None
        if (
            expected_value is None
            or actual_value is None
            or actual_value != expected_value
        ):
            mismatched.append(label)
    return mismatched
