"""Optional local desktop extraction bridge using ~/.strategy-lab-phase0/venv."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
PROBE_SCRIPT = REPO_ROOT / "scripts" / "strategy_lab_probe.py"
DEFAULT_EXTRACT_PYTHON = Path.home() / ".strategy-lab-phase0" / "venv" / "bin" / "python"
_SAFE_ID = re.compile(r"^[a-f0-9]{16,64}$")
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def _extract_python() -> Optional[Path]:
    override = os.getenv("STRATEGY_LAB_EXTRACT_PYTHON")
    candidate = Path(override) if override else DEFAULT_EXTRACT_PYTHON
    if candidate.is_file() and os.access(candidate, os.X_OK) and PROBE_SCRIPT.is_file():
        return candidate
    return None


def _extraction_dir(source_id: str, store_root: Path) -> Path:
    if not _SAFE_ID.fullmatch(source_id):
        raise ValueError("invalid source id")
    return store_root / "extractions" / source_id


def trigger_desktop_extraction(
    source_id: str,
    filename: str,
    data: bytes,
    store_root: Path,
) -> Optional[Dict[str, Any]]:
    """Launch strategy_lab_probe.py extract in the background if desktop venv exists."""
    python_exe = _extract_python()
    if python_exe is None:
        return None

    out_dir = _extraction_dir(source_id, store_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _SAFE_NAME.sub("_", Path(filename or "video.mp4").name).lstrip(".") or "video.mp4"
    input_path = out_dir / safe_name
    input_path.write_bytes(data)

    log_path = out_dir / "extract.log"
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    with log_path.open("ab") as log_file:
        proc = subprocess.Popen(
            [str(python_exe), str(PROBE_SCRIPT), "extract", str(input_path), str(out_dir / "output")],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    (out_dir / "pid").write_text(str(proc.pid), encoding="utf-8")
    return {"status": "started", "pid": proc.pid, "output_dir": str(out_dir / "output")}


def _is_pid_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    stat_path = Path(f"/proc/{pid}/stat")
    if stat_path.is_file():
        try:
            # State 'Z' means zombie (already exited, waiting to be reaped).
            state = stat_path.read_text(encoding="utf-8").split(") ", 1)[1][0]
            if state == "Z":
                return False
        except (OSError, IndexError):
            pass
    return True


def get_extraction_status(source_id: str, store_root: Path) -> Dict[str, Any]:
    """Return status and available artifact metadata for a source's desktop extraction."""
    out_dir = _extraction_dir(source_id, store_root)
    artifacts_dir = out_dir / "output"
    available = _extract_python() is not None

    if not out_dir.exists():
        return {
            "status": "not_started" if available else "unavailable",
            "desktop_available": available,
            "artifacts": {},
        }

    run_json = artifacts_dir / "run.json"
    pid_file = out_dir / "pid"
    running = False
    if pid_file.is_file():
        try:
            running = _is_pid_running(int(pid_file.read_text(encoding="utf-8").strip()))
        except ValueError:
            running = False

    artifacts = {}
    for name in ("run.json", "transcript.json", "metrics.json", "ocr.json"):
        path = artifacts_dir / name
        if path.is_file():
            artifacts[name] = path.stat().st_size

    if run_json.is_file():
        status = "complete"
    elif running:
        status = "running"
    else:
        status = "failed" if (out_dir / "extract.log").is_file() else "not_started"

    frames_dir = artifacts_dir / "frames"
    live_frame_count = len(list(frames_dir.glob("*.png"))) if frames_dir.is_dir() else 0

    if status == "complete":
        stage = "complete"
    elif status == "running":
        if (artifacts_dir / "transcript.json").is_file():
            stage = "finalizing"
        elif (artifacts_dir / "ocr.json").is_file():
            stage = "transcribing"
        elif live_frame_count > 0:
            stage = "ocr"
        else:
            stage = "frames"
    elif status == "failed":
        stage = "failed"
    else:
        stage = "idle"

    elapsed_seconds = None
    if pid_file.is_file() and status in ("running", "complete"):
        try:
            end_ts = run_json.stat().st_mtime if run_json.is_file() else __import__("time").time()
            elapsed_seconds = max(0, int(end_ts - pid_file.stat().st_mtime))
        except OSError:
            pass

    payload: Dict[str, Any] = {
        "status": status,
        "stage": stage,
        "desktop_available": available,
        "artifacts": artifacts,
        "frame_count": live_frame_count,
    }
    if elapsed_seconds is not None:
        payload["elapsed_seconds"] = elapsed_seconds
    if run_json.is_file():
        try:
            run_data = json.loads(run_json.read_text(encoding="utf-8"))
            payload["frame_count"] = len(run_data.get("frames") or []) or live_frame_count
            payload["device"] = run_data.get("device")
        except (OSError, ValueError):
            pass
    return payload
