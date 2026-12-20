"""Inbox UI and submitted-source display for Strategy Lab Phase 1.

Reads job-state files under $LAB/.jobs/ and provides CLI
commands `inbox list` and `inbox show <id>`.

Interfaces:
- inbox_list() -> list[dict] — each dict: id, status, source_sha256, channel, elapsed_seconds, evidence_summary
- inbox_show(job_id: str) -> dict — full job record + evidence snippet
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

LAB_DIR = Path(os.environ.get("LAB_DIR", Path(__file__).resolve().parents[1].parent))
JOBS_DIR = LAB_DIR / ".jobs"


def inbox_list() -> list[dict]:
    """Return a list of job summaries from $LAB/.jobs/.

    Each dict contains: id, status, source_sha256, channel, elapsed_seconds, evidence_summary.
    If .jobs/ directory does not exist, returns an empty list.
    """
    if not JOBS_DIR.is_dir():
        return []

    summaries = []
    for job_dir in sorted(JOBS_DIR.iterdir(), key=lambda p: p.name):
        if not job_dir.is_dir():
            continue
        job_id = job_dir.name
        status_path = job_dir / "status.json"
        if status_path.is_file():
            try:
                status_data = json.loads(status_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                status_data = {"status": "unknown"}
        else:
            status_data = {"status": "unknown"}

        # elapsed_seconds: compute from created timestamp if available
        created_str = status_data.get("created", "")
        elapsed = 0.0
        if created_str:
            try:
                created_ts = float(created_str)
                elapsed = max(0.0, time.time() - created_ts)
            except (ValueError, TypeError):
                elapsed = 0.0

        # evidence_summary: first 3 OCR labels + symbol conflict status
        ocr_labels = status_data.get("ocr_labels")
        if not ocr_labels:  # empty list or None/falsy → try reading from ocr.json
            # Try reading from ocr.json in the job directory
            ocr_path = job_dir / "ocr.json"
            if ocr_path.is_file():
                try:
                    ocr_data = json.loads(ocr_path.read_text(encoding="utf-8"))
                    predictions = ocr_data.get("frames", [])
                    if isinstance(predictions, list):
                        preds = []
                        for frame in predictions:
                            if isinstance(frame, dict):
                                for pred in frame.get("predictions", []):
                                    if isinstance(pred, dict):
                                        t = pred.get("text", "")
                                        if isinstance(t, str) and t:
                                            preds.append(t)
                        ocr_labels = preds
                    else:
                        ocr_labels = []
                except (json.JSONDecodeError, OSError):
                    ocr_labels = []
            else:
                ocr_labels = []
        if isinstance(ocr_labels, list):
            top3 = ocr_labels[:3]
        else:
            top3 = []
        symbol_conflict = status_data.get("symbol_conflict", False)
        if not isinstance(symbol_conflict, bool):
            symbol_conflict = False

        summaries.append(
            {
                "id": job_id,
                "status": status_data.get("status", "unknown"),
                "source_sha256": status_data.get("source_sha256", "—"),
                "channel": status_data.get("import_channel", "—"),
                "elapsed_seconds": round(elapsed, 1),
                "evidence_summary": f"{'+'.join(top3) if top3 else ''} {'(symbol conflict)' if symbol_conflict else ''}".strip(),
            }
        )

    return summaries


def inbox_show(job_id: str) -> dict:
    """Return the full job record for *job_id*.

    Returns a dict with the complete job data, or raises ValueError if not found.
    The dict includes: id, status, source_sha256, import_channel, channel, elapsed_seconds, evidence_summary,
    plus any additional evidence fields (ocr.json, transcript.json, etc.).
    """
    job_dir = JOBS_DIR / job_id
    status_path = job_dir / "status.json"
    if not job_dir.is_dir() or not status_path.is_file():
        raise ValueError(f"Job {job_id} not found")

    status_data = json.loads(status_path.read_text(encoding="utf-8"))

    # Compute elapsed time
    created_str = status_data.get("created", "")
    elapsed = 0.0
    if created_str:
        try:
            created_ts = float(created_str)
            elapsed = max(0.0, time.time() - created_ts)
        except (ValueError, TypeError):
            elapsed = 0.0

    result = {
        "id": job_id,
        "status": status_data.get("status", "unknown"),
        "source_sha256": status_data.get("source_sha256", "—"),
        "import_channel": status_data.get("import_channel", "—"),
        "channel": status_data.get("import_channel", "—"),
        "elapsed_seconds": round(elapsed, 1),
        "evidence_summary": status_data.get("evidence_summary", "—"),
    }

    # Include additional evidence files as a snippet
    evidence_snippet = {}
    for key in ("ocr", "transcript", "metrics"):
        evidence_path = job_dir / f"{key}.json"
        if evidence_path.is_file():
            try:
                evidence_snippet[key] = json.loads(evidence_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass

    if evidence_snippet:
        result["evidence_snippet"] = evidence_snippet

    return result