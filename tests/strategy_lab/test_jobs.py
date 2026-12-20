"""Tests for strategy lab job persistence and state model."""

from pathlib import Path
import json
import subprocess
import time
import os

from scripts.strategy_lab_jobs import (
    JobStatus,
    job_sha256,
    job_write_run,
    job_status,
    job_status_show,
    job_retry,
    job_metrics,
    job_cleanup,
    job_cleanup_all,
    LAB_DIR,
)


def test_job_sha256_dedup():
    """Same source bytes → identical SHA-256; different source → different SHA-256."""
    from pathlib import Path
    import tempfile

    # Create two temp files with identical content
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".mp4", delete=False) as f:
        f.write(b"identical source content")
        path1 = Path(f.name)

    with tempfile.NamedTemporaryFile(mode="wb", suffix=".mp4", delete=False) as f:
        f.write(b"identical source content")
        path2 = Path(f.name)

    # Create a different source
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".mp4", delete=False) as f:
        f.write(b"different source content")
        path3 = Path(f.name)

    try:
        sha1 = job_sha256(path1)
        sha2 = job_sha256(path2)
        sha3 = job_sha256(path3)

        assert sha1 == sha2, "Identical source should produce identical SHA-256"
        assert sha1 != sha3, "Different source should produce different SHA-256"
    finally:
        path1.unlink(missing_ok=True)
        path2.unlink(missing_ok=True)
        path3.unlink(missing_ok=True)


def test_job_status_show():
    """job_status_show prints a one-line status summary for a created job."""
    job_id = "show-test-001"
    job_dir = LAB_DIR / ".jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "status.json").write_text(
        json.dumps({"status": "extracted", "source_sha256": "a" * 64, "import_channel": "file"}),
        encoding="utf-8",
    )
    # Capture stdout
    import io
    from contextlib import redirect_stdout
    f = io.StringIO()
    with redirect_stdout(f):
        job_status_show(job_id)
    output = f.getvalue().strip()
    assert job_id in output
    assert "extracted" in output
    assert "sha256" in output.lower() or "a" * 16 in output

    # Clean up
    import shutil
    shutil.rmtree(LAB_DIR / ".jobs" / job_id)


def test_job_retry_pending():
    """job_retry on a PENDING job is accepted (no-op)."""
    job_id = "retry-pending-001"
    job_dir = LAB_DIR / ".jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "status.json").write_text(
        json.dumps({"status": "pending", "source_sha256": "b" * 64, "import_channel": "file"}),
        encoding="utf-8",
    )

    result = job_retry(job_id)
    assert result is True  # no-op, but accepted

    # Verify status is still PENDING
    status = job_status(job_id)
    assert status["status"] == "pending"

    # Clean up
    import shutil
    shutil.rmtree(LAB_DIR / ".jobs" / job_id)


def test_job_retry_state_transition():
    """job_retry on a FAILED job → RETRYING → on re-extract → EXTRACTED."""
    job_id = "retry-transition-001"
    job_dir = LAB_DIR / ".jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "status.json").write_text(
        json.dumps({"status": "failed", "source_sha256": "c" * 64, "import_channel": "file", "uncertainties": []}),
        encoding="utf-8",
    )

    # Retry should be accepted
    result = job_retry(job_id)
    assert result is True

    # Status should be RETRYING
    status = job_status(job_id)
    assert status["status"] == "retrying"

    # Now re-extract by writing EXTRACTED status
    (job_dir / "status.json").write_text(
        json.dumps({"status": "extracted", "source_sha256": "c" * 64, "import_channel": "file", "metrics": {"elapsed_seconds": 10, "peak_rss_bytes": 1000, "output_bytes": 500}}),
        encoding="utf-8",
    )

    # After re-extraction, status should be EXTRACTED
    status = job_status(job_id)
    assert status["status"] == "extracted"

    # Clean up
    import shutil
    shutil.rmtree(LAB_DIR / ".jobs" / job_id)


def test_job_metrics():
    """job_metrics returns elapsed_seconds, peak_rss_bytes, output_bytes."""
    job_id = "metrics-test-001"
    job_dir = LAB_DIR / ".jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "status.json").write_text(
        json.dumps({"status": "extracted", "source_sha256": "d" * 64, "import_channel": "file"}),
        encoding="utf-8",
    )
    (job_dir / "metrics.json").write_text(
        json.dumps({"elapsed_seconds": 42, "peak_rss_bytes": 5000, "output_bytes": 1000}),
        encoding="utf-8",
    )

    metrics = job_metrics(job_id)
    assert metrics["elapsed_seconds"] == 42
    assert metrics["peak_rss_bytes"] == 5000
    assert metrics["output_bytes"] == 1000

    # Clean up
    import shutil
    shutil.rmtree(LAB_DIR / ".jobs" / job_id)


def test_job_cleanup_removes_old():
    """job_cleanup removes a job directory older than the TTL."""
    from scripts.strategy_lab_jobs import job_cleanup

    job_dir = LAB_DIR / ".jobs" / "old-job-001"
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "status.json").write_text(
        json.dumps({"status": "extracted"}),
        encoding="utf-8",
    )
    # Set mtime to 40 days ago
    os.utime(job_dir, (time.time() - 40 * 86400, time.time() - 40 * 86400))

    # Run cleanup with TTL of 30 days
    deleted = job_cleanup("old-job-001", ttl_days=30)
    assert deleted == 1  # Should have deleted the old job

    # Verify it's gone
    assert not (LAB_DIR / ".jobs" / "old-job-001").exists()


def test_job_cleanup_all():
    """job_cleanup_all removes all job directories older than the TTL."""
    from scripts.strategy_lab_jobs import job_cleanup_all

    jobs_dir = LAB_DIR / ".jobs"
    jobs_dir.mkdir(parents=True, exist_ok=True)

    # Create two job directories
    job_dir1 = LAB_DIR / ".jobs" / "old-job-001"
    job_dir1.mkdir(parents=True, exist_ok=True)
    (job_dir1 / "status.json").write_text(json.dumps({"status": "extracted"}), encoding="utf-8")
    os.utime(job_dir1, (time.time() - 40 * 86400, time.time() - 40 * 86400))

    job_dir2 = LAB_DIR / ".jobs" / "new-job-001"
    job_dir2.mkdir(parents=True, exist_ok=True)
    (job_dir2 / "status.json").write_text(json.dumps({"status": "extracted"}), encoding="utf-8")
    # mtime is recent

    deleted = job_cleanup_all(ttl_days=30)
    assert deleted == 1  # Only the old job should be deleted

    # Clean up remaining
    import shutil
    shutil.rmtree(LAB_DIR / ".jobs" / "new-job-001")
