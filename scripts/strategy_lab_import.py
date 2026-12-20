from __future__ import annotations

import hashlib
import json
import subprocess
import uuid
from pathlib import Path

from scripts.strategy_lab_video import validate_reel_url
from scripts.strategy_lab_jobs import job_path, job_write_run, job_status_file, job_sha256, JobStatus

LAB_DIR = Path(__file__).resolve().parents[1]  # $LAB
IMPORTS_DIR = LAB_DIR / "imports"
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]

MAX_FILE_SIZE = 64 * 1024 * 1024  # 64 MiB
SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".avi", ".py"}


def validate_source(source: str, channel: str) -> dict:
    source_path = Path(source)
    if channel == "file":
        return _validate_file_source(source_path)
    if channel == "url":
        return _validate_url_source(source)
    return {"valid": False, "reason": "unsupported_extension"}


def _is_inside_git(source_path: Path) -> bool:
    try:
        repo_root = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
        ).decode().strip()
        repo_root_path = Path(repo_root)
        try:
            source_path.resolve().relative_to(repo_root_path)
            return True
        except ValueError:
            return False
    except Exception:
        return False


def _compute_sha256(source_path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with source_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1_048_576), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _check_dedup(source_path: Path) -> dict | None:
    sha = _compute_sha256(source_path)
    if sha is None:
        return None
    jobs_dir = Path(LAB_DIR) / ".jobs"
    if not jobs_dir.is_dir():
        return None
    for job_dir in jobs_dir.iterdir():
        if not job_dir.is_dir():
            continue
        status_path = job_dir / "status.json"
        if not status_path.is_file():
            continue
        try:
            status_data = json.loads(status_path.read_text(encoding="utf-8"))
            if status_data.get("source_sha256") == sha:
                return {"valid": False, "reason": "dedup_skipped", "job_id": job_dir.name}
        except (json.JSONDecodeError, OSError):
            pass
    return None


def _validate_file_source(source_path: Path) -> dict:
    # 1. Extension check — reject unsupported extensions first
    if source_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return {"valid": False, "reason": "unsupported_extension"}

    # 2. Inside Git check — files inside the repo must not be re-uploaded
    # Only check for files with supported extensions
    if _is_inside_git(source_path):
        return {"valid": False, "reason": "inside_git"}

    # 3. Dedup check — if same SHA-256 already has a job, skip
    dedup_result = _check_dedup(source_path)
    if dedup_result is not None:
        return dedup_result

    # 4. File size check
    try:
        file_size = source_path.stat().st_size
    except OSError:
        return {"valid": False, "reason": "unsupported_extension"}

    if file_size > MAX_FILE_SIZE:
        return {"valid": False, "reason": "file_too_large"}

    # 5. Return valid with empty job_id
    return {"valid": True, "job_id": ""}


def _validate_url_source(url: str) -> dict:
    validation = validate_reel_url(url)
    if not validation["valid"]:
        return {"valid": False, "reason": validation.get("reason", "instagram_blocked")}
    if validation.get("shortcode") == "unknown":
        return {"valid": False, "reason": "instagram_blocked"}
    return {"valid": True, "job_id": ""}


def import_file(path: str, job_id: str | None = None) -> dict:
    """Validate a local video file and launch the probe as a job.

    Delegates validation to validate_source. If validation passes,
    creates a job and launches the probe with the local file as source.

    Returns a dict: {"valid": True, "job_id": "..."} or
    {"valid": False, "reason": "..."}.
    """
    # Delegate to validate_source which handles extension, size, dedup, Git check
    validation = validate_source(path, "file")
    if not validation["valid"]:
        return validation

    # Dedup already checked in validate_source; skip if dedup_skipped
    if validation.get("reason") == "dedup_skipped":
        return {"valid": False, "reason": "dedup_skipped"}

    # Outside Git check already done in validate_source

    # Create a job and launch the probe
    from scripts.strategy_lab_jobs import job_write_run, JobStatus

    job_id = job_id or f"import-{hashlib.sha256(open(path, 'rb').read()).hexdigest()[:16]}"
    job_write_run(job_id, {"status": JobStatus.EXTRACTING.value,
                           "source_sha256": validation.get("job_id", ""),
                           "import_channel": "file"})

    # Launch the probe with the local file
    subprocess.run(
        [sys.executable, "-B", "-m", "scripts.strategy_lab_probe", "extract",
         path, "$LAB/run"],
    )

    return {"valid": True, "job_id": job_id}


def import_url(url: str, job_id: str | None = None) -> dict:
    IMPORTS_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)

    # Validate the URL
    validation = validate_reel_url(url)
    if not validation["valid"]:
        from scripts.strategy_lab_jobs import job_write_run, JobStatus
        job_id = job_id or "import-" + validation.get("shortcode", "unknown")
        return {"valid": False, "reason": validation.get("reason", "unknown"),
                "job_id": job_write_run(job_id, {"status": JobStatus.FAILED.value,
                                                  "source_sha256": "",
                                                  "import_channel": "url"})}

    shortcode = validation["shortcode"]
    target_path = IMPORTS_DIR / f"{shortcode}.mp4"
    if target_path.is_file():
        source_for_probe = str(target_path)
    else:
        attempt = 0
        while attempt < 3:
            attempt += 1
            result = subprocess.run(
                ["curl", "--fail", "--location", "--max-time", "60",
                 "--output", str(target_path), url],
                capture_output=True, text=True,
            )
            if result.returncode == 0 and target_path.is_file() and target_path.stat().st_size > 0:
                break
        else:
            from scripts.strategy_lab_jobs import job_write_run, JobStatus
            job_id = job_id or "import-" + shortcode
            return {"valid": False, "reason": "Failed to download reel video",
                    "job_id": job_write_run(job_id, {"status": JobStatus.FAILED.value,
                                                      "source_sha256": "",
                                                      "import_channel": "url"})}

        source_for_probe = str(target_path)

    from scripts.strategy_lab_jobs import job_write_run, JobStatus
    job_id = job_id or "import-" + shortcode
    return {"valid": True, "job_id": job_write_run(job_id, {"status": JobStatus.EXTRACTING.value,
                                                           "source_sha256": "",
                                                           "import_channel": "url"})}


import sys
