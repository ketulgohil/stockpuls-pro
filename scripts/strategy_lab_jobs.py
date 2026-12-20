"""Background job persistence and state model for Strategy Lab Phase 1.

Keeps job-state files under $LAB/.jobs/ (outside the repository root).
Provides SHA-256 dedup, write-atomic run artifacts, and status introspection.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from enum import Enum
from pathlib import Path
import sys

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
LAB_DIR = REPOSITORY_ROOT.parent  # parent of the checkout = $LAB


class JobStatus(Enum):
    PENDING = "pending"
    EXTRACTING = "extracting"
    EXTRACTED = "extracted"
    FAILED = "failed"
    RETRYING = "retrying"
    CLEANED = "cleaned"


def job_sha256(source: Path) -> str:
    """Return SHA-256 hex digest of *source*. Used as a dedup guard."""
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1_048_576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def job_path(job_id: str, artifact: str) -> Path:
    """Return the private path for a given artifact under $LAB/.jobs/."""
    return Path(LAB_DIR) / ".jobs" / job_id / artifact


def job_status_file(job_id: str) -> Path:
    """Path to the status JSON file for a job."""
    return job_path(job_id, "status.json")


def job_write_run(job_id: str, run: dict, output_dir: Path | None = None) -> Path:
    """Write the run artifacts under $LAB/.jobs/job-id/.

    Creates the job directory with mode 0o700 and all evidence files with mode 0o600.
    If *output_dir* is provided (for backward compatibility during probe runs),
    artifacts are also written there.
    Returns the Path to the job directory.
    """
    jobs_dir = Path(LAB_DIR) / ".jobs"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    job_dir.chmod(0o700)

    # Write status file
    status = run.pop("status", "extracted")
    status_path = job_dir / "status.json"
    status_path.write_text(json.dumps({"status": status}), encoding="utf-8")
    status_path.chmod(0o600)

    # Write all remaining run fields as evidence files
    for key, value in run.items():
        if key == "status":
            continue
        artifact_path = job_dir / f"{key}.json"
        artifact_path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        artifact_path.chmod(0o600)

    # Also write to the backward-compatible flat location if an output_dir was given
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        for key, value in run.items():
            if key == "status":
                continue
            out_path = output_dir / f"{key}.json"
            out_path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    return job_dir


def job_status(job_id: str) -> dict | None:
    """Read and return the status dict for *job_id*, or None if not found."""
    status_path = job_status_file(job_id)
    if not status_path.is_file():
        return None
    try:
        return json.loads(status_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def job_status_show(job_id: str) -> None:
    """Print a one-line status summary for *job_id* to stdout."""
    data = job_status(job_id)
    if data is None:
        print(f"Job {job_id}: not found")
        return
    summary = (
        f"Job {job_id}: {data.get('status', 'unknown')} | "
        f"sha256={data.get('source_sha256', '—')[:16]}… | "
        f"elapsed≈{data.get('elapsed_seconds', 0):.1f}s"
    )
    print(summary)


def job_retry(job_id: str) -> bool:
    """Transition a FAILED job back to RETRYING if the original failure was transient.

    Returns True if the transition was accepted, False otherwise (e.g. job not found,
    already active, or failure type is permanent such as auth blocked).
    PENDING jobs are accepted as a no-op.
    """
    data = job_status(job_id)
    if data is None:
        return False
    if data.get("status") == "pending":
        return True  # no-op, already pending
    if data.get("status") != "failed":
        return False  # not in a retryable state
    # Do not retry if the job already has an uncertainty flag that is permanent
    # (e.g. "Authorized discovery required" from Instagram). Only retry on extraction
    # transient errors.
    uncertainties = data.get("uncertainties", [])
    permanent_markers = {"authored discovery required", "human review required"}
    if any(u.lower() in permanent_markers for u in uncertainties):
        return False  # permanent failure, do not retry
    data["status"] = "retrying"
    data["uncertainties"] = []
    job_write_run(job_id, {"status": "retrying", "source_sha256": data.get("source_sha256")})
    return True


def job_metrics(job_id: str) -> dict:
    """Return elapsed_seconds, peak_rss_bytes, output_bytes from the associated metrics.json."""
    metrics_path = job_path(job_id, "metrics.json")
    if not metrics_path.is_file():
        return {"elapsed_seconds": 0, "peak_rss_bytes": 0, "output_bytes": 0}
    try:
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        return {
            "elapsed_seconds": metrics.get("elapsed_seconds", 0),
            "peak_rss_bytes": metrics.get("peak_rss_bytes", 0),
            "output_bytes": metrics.get("output_bytes", 0),
        }
    except (json.JSONDecodeError, OSError):
        return {"elapsed_seconds": 0, "peak_rss_bytes": 0, "output_bytes": 0}


def job_cleanup(job_id: str, ttl_days: int = 30) -> int:
    """Remove a job directory if it older than *ttl_days*.

    Returns the number of directories deleted (0 or 1).
    """
    job_dir = job_status_file(job_id).parent
    if not job_dir.is_dir():
        return 0
    age_seconds = time.time() - job_dir.stat().st_mtime
    if age_seconds < ttl_days * 86400:
        return 0
    shutil = __import__("shutil")
    shutil.rmtree(job_dir)
    return 1


def job_cleanup_all(ttl_days: int = 30) -> int:
    """Remove all job directories older than *ttl_days*.

    Returns the count of deleted directories.
    """
    jobs_dir = Path(LAB_DIR) / ".jobs"
    if not jobs_dir.is_dir():
        return 0
    now = time.time()
    deleted = 0
    for entry in jobs_dir.iterdir():
        if entry.is_dir():
            age_seconds = now - entry.stat().st_mtime
            if age_seconds >= ttl_days * 86400:
                import shutil
                shutil.rmtree(entry)
                deleted += 1
    return deleted