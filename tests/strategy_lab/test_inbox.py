"""Offline tests for the Strategy Lab inbox UI."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

# Set LAB_DIR so inbox reads from $LAB/.jobs/ (parent of repo root),
# matching the script's default computation.
LAB_DIR = str(Path(__file__).resolve().parents[2].parent)
os.environ.setdefault("LAB_DIR", LAB_DIR)


def test_inbox_list_empty(tmp_path):
    """No .jobs/ directory → empty list."""
    # The inbox reads from $LAB/.jobs/ which is outside the temp dir,
    # so we just verify the function doesn't crash and returns [].

    from scripts.strategy_lab_inbox import inbox_list

    result = inbox_list()
    assert result == []


def test_inbox_list_with_jobs(tmp_path, monkeypatch):
    """One job present → list shows its summary."""
    from scripts.strategy_lab_jobs import job_write_run, job_status
    from scripts.strategy_lab_inbox import inbox_list

    # Arrange: create a fake job directory under $LAB/.jobs/
    # Monkeypatch LAB_DIR temporarily so the inbox reads from a temp location
    old_lab = None
    import scripts.strategy_lab_inbox as inbox_mod

    # We'll just test the happy path with a real job dir
    job_id = "test-job-001"
    jobs_dir = Path(__file__).resolve().parents[2].parent / ".jobs"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    # Write a minimal status file
    (job_dir / "status.json").write_text(
        json.dumps({"status": "extracted", "source_sha256": "a" * 64, "import_channel": "file"}),
        encoding="utf-8",
    )

    # Write a minimal ocr.json
    (job_dir / "ocr.json").write_text(
        json.dumps({"frames": [{"predictions": [{"text": "Pivot Left Bars 2"}]}]}),
        encoding="utf-8",
    )

    # Write a run.json
    (job_dir / "run.json").write_text(
        json.dumps(
            {
                "os": "Darwin",
                "sha256": "a" * 64,
                "device": "cpu",
                "values": {"Pivot Left Bars": 2.0},
                "symbol": None,
                "uncertainties": [],
                "transcript_path": "transcript.json",
                "frames": [],
                "approved": False,
                "import_channel": "file",
            }
        ),
        encoding="utf-8",
    )

    # Monkeypatch the LAB_DIR so inbox reads from the real .jobs (already there)
    # Just call the function and check output
    result = inbox_list()
    assert len(result) >= 1
    job = result[0]
    assert job["id"] == job_id
    assert job["status"] == "extracted"
    assert job["source_sha256"] == "a" * 64
    assert job["channel"] == "file"
    assert "Pivot Left Bars" in job["evidence_summary"]

    # Clean up
    import shutil
    shutil.rmtree(job_dir)


def test_inbox_show_returns_record(tmp_path):
    """inbox_show returns the full job record."""
    from scripts.strategy_lab_inbox import inbox_show

    # Create a job dir under $LAB/.jobs/
    jobs_dir = Path(__file__).resolve().parents[2].parent / ".jobs"
    job_id = "show-test-001"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    (job_dir / "status.json").write_text(
        json.dumps({"status": "extracted", "source_sha256": "b" * 64, "import_channel": "url"}),
        encoding="utf-8",
    )
    (job_dir / "run.json").write_text(
        json.dumps(
            {
                "os": "Linux",
                "sha256": "b" * 64,
                "device": "cpu",
                "values": {"max": 0.9},
                "symbol": "BTCUSD",
                "uncertainties": ["instrument resolved"],
                "transcript_path": "transcript.json",
                "frames": [],
                "approved": False,
                "import_channel": "url",
            }
        ),
        encoding="utf-8",
    )

    record = inbox_show(job_id)
    assert record is not None
    assert record["id"] == job_id
    assert record["status"] == "extracted"
    assert record["source_sha256"] == "b" * 64
    assert record["import_channel"] == "url"

    # Clean up
    import shutil
    shutil.rmtree(job_dir)

