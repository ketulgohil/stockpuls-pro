"""Optional local desktop extraction bridge using ~/.strategy-lab-phase0/venv."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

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


def _select_extractor_command(input_path: Path, artifacts_dir: Path) -> Optional[tuple[str, List[str]]]:
    """Choose extractor backend: STRATEGY_LAB_EXTRACTOR=gemini, local desktop venv, or Gemini API fallback."""
    from .gemini_extract import is_gemini_extractor_available

    preference = os.getenv("STRATEGY_LAB_EXTRACTOR", "").strip().lower()
    desktop_python = _extract_python()

    if preference == "gemini" and is_gemini_extractor_available():
        return (
            "gemini",
            [sys.executable, "-m", "core.strategy_lab.gemini_extract", str(input_path), str(artifacts_dir)],
        )
    if desktop_python is not None:
        return (
            "desktop",
            [str(desktop_python), str(PROBE_SCRIPT), "extract", str(input_path), str(artifacts_dir)],
        )
    if is_gemini_extractor_available():
        return (
            "gemini",
            [sys.executable, "-m", "core.strategy_lab.gemini_extract", str(input_path), str(artifacts_dir)],
        )
    return None


def _extractor_available() -> bool:
    from .gemini_extract import is_gemini_extractor_available

    return _extract_python() is not None or is_gemini_extractor_available()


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
    """Launch desktop venv extractor or Gemini API fallback in the background."""
    out_dir = _extraction_dir(source_id, store_root)
    artifacts_dir = out_dir / "output"
    safe_name = _SAFE_NAME.sub("_", Path(filename or "video.mp4").name).lstrip(".") or "video.mp4"
    input_path = out_dir / safe_name

    selected = _select_extractor_command(input_path, artifacts_dir)
    if selected is None:
        return None
    engine, command = selected

    if artifacts_dir.exists():
        shutil.rmtree(artifacts_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    input_path.write_bytes(data)

    log_path = out_dir / "extract.log"
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    with log_path.open("wb") as log_file:
        proc = subprocess.Popen(
            command,
            cwd=str(REPO_ROOT),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    (out_dir / "pid").write_text(str(proc.pid), encoding="utf-8")
    return {"status": "started", "engine": engine, "pid": proc.pid, "output_dir": str(artifacts_dir)}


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


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


VIDEO_WATCHLIST_PATH = REPO_ROOT / "data" / "video_watchlist.json"
_STOP_WORDS = {"ON", "IN", "AT", "IT", "IS", "BE", "OR", "BY", "TO", "UP", "NO", "AS", "OF", "ALL", "ARE", "FOR", "NEW", "TOP", "MAX", "MIN", "ONE", "TWO", "DAY", "END", "SET", "LOW", "HIGH", "YES", "NOT", "AND", "THE", "OUT", "NOW", "HOW", "GET", "RUN", "BUY", "SELL"}


def _extract_mentioned_nse_stocks(text: str) -> list[str]:
    """Match uppercase NSE tickers from ALL_SYMBOLS mentioned in OCR/transcript text."""
    try:
        from core.data_fetcher import ALL_SYMBOLS
    except Exception:
        return []
    known = {
        sym.upper().replace(".NS", "").replace(".BO", "").strip()
        for sym in ALL_SYMBOLS
    }
    tokens = set(re.findall(r"\b[A-Z][A-Z0-9&\-]{2,19}\b", text))
    found = sorted(t for t in tokens if t in known and t not in _STOP_WORDS)
    return found[:25]


def _append_video_watchlist(source_id: str, symbols: list[str]) -> None:
    """Persist mentioned NSE stocks so paper_trial watches and reviews them next session."""
    if not symbols:
        return
    try:
        existing = _read_json(VIDEO_WATCHLIST_PATH)
        if not isinstance(existing, dict):
            existing = {"symbols": {}, "updated_at": None}
        by_symbol = existing.setdefault("symbols", {})
        now_iso = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
        for sym in symbols:
            by_symbol[sym] = {
                "symbol": sym,
                "source_id": source_id,
                "added_at": now_iso,
            }
        existing["updated_at"] = now_iso
        VIDEO_WATCHLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
        VIDEO_WATCHLIST_PATH.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    except OSError:
        pass


def _auto_register_assets(
    source_id: str,
    store_root: Path,
    ocr_lines: list[dict],
    combined_text: str,
    matched_strategy: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Auto-register detected strategies and indicators into Strategy Lab SQLite store."""
    registered_strategy = None
    registered_indicator = None
    lower = combined_text.lower()
    try:
        from . import Store
        from .indicators import create_indicator, seed_agp123r
        from .media import LabError
        from .strategies import create_strategy

        store = Store(store_root)
        if matched_strategy and matched_strategy["key"] == "agp123r":
            seeded = seed_agp123r(store)
            registered_indicator = {
                "slug": seeded["indicator"]["slug"],
                "name": seeded["indicator"]["name"],
                "chart_kind": "AGP123R 1-2-3",
                "created": bool(seeded.get("created")),
            }
            try:
                strat = create_strategy(
                    store,
                    slug="agp123r-reversal-approx",
                    name="AGP123R 1-2-3 Reversal Strategy (Approx)",
                    description=f"Auto-registered from video source {source_id}.",
                    timeframe="5m",
                    fidelity="approximate",
                )
                registered_strategy = {"slug": strat["slug"], "name": strat["name"], "created": True}
            except LabError as exc:
                if exc.code == "duplicate_strategy":
                    registered_strategy = {
                        "slug": "agp123r-reversal-approx",
                        "name": "AGP123R 1-2-3 Reversal Strategy (Approx)",
                        "created": False,
                    }
        elif matched_strategy and matched_strategy["key"] == "msfg_bubble_v1":
            try:
                ind = create_indicator(
                    store,
                    slug="msfg-bubble-v1",
                    name="MSFG Bubble V1 (Market State Fear & Greed, Approx)",
                    fidelity="approximate",
                    status="draft",
                    description=f"Auto-registered from video source {source_id}. Uses Fast/Slow EMA + DMI/ADX momentum.",
                )
                registered_indicator = {"slug": ind["slug"], "name": ind["name"], "chart_kind": "MSFG Bubble V1", "created": True}
            except LabError as exc:
                if exc.code == "duplicate_indicator":
                    registered_indicator = {
                        "slug": "msfg-bubble-v1",
                        "name": "MSFG Bubble V1 (Market State Fear & Greed, Approx)",
                        "chart_kind": "MSFG Bubble V1",
                        "created": False,
                    }
        else:
            # Generic indicator registration when OCR mentions an actual indicator name
            _toolbar_noise = {"indicators", "indicators, metrics, and strategies", "indicator"}
            ind_hint = next(
                (
                    item["text"] for item in ocr_lines
                    if item["text"].strip().lower() not in _toolbar_noise
                    and ("indicator" in item["text"].lower() or "macd" in item["text"].lower() or "ema" in item["text"].lower() or "trailing stop" in item["text"].lower())
                ),
                None,
            )
            if ind_hint:
                slug = re.sub(r"[^a-z0-9]+", "-", ind_hint.lower()).strip("-")[:48] or f"ind-{source_id[:8]}"
                try:
                    ind = create_indicator(
                        store,
                        slug=slug,
                        name=ind_hint[:80],
                        fidelity="approximate",
                        status="draft",
                        description=f"Auto-detected from video source {source_id}.",
                    )
                    registered_indicator = {"slug": ind["slug"], "name": ind["name"], "chart_kind": None, "created": True}
                except LabError as exc:
                    if exc.code == "duplicate_indicator":
                        registered_indicator = {"slug": slug, "name": ind_hint[:80], "chart_kind": None, "created": False}

            if any(kw in lower for kw in ("strategy", "breakout", "reversal", "pullback", "retest", "scalp", "swing")):
                slug = f"video-strategy-{source_id[:8]}"
                try:
                    strat = create_strategy(
                        store,
                        slug=slug,
                        name=f"Video Strategy ({source_id[:8]})",
                        description=f"Auto-registered from video source {source_id}.",
                        fidelity="approximate",
                    )
                    registered_strategy = {"slug": strat["slug"], "name": strat["name"], "created": True}
                except LabError as exc:
                    if exc.code == "duplicate_strategy":
                        registered_strategy = {"slug": slug, "name": f"Video Strategy ({source_id[:8]})", "created": False}
    except Exception:
        pass
    return {
        "registered_strategy": registered_strategy,
        "registered_indicator": registered_indicator,
    }


def _build_auto_summary(artifacts_dir: Path, source_id: str = "", store_root: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Auto-classify completed extraction artifacts and cache summary.json."""
    summary_path = artifacts_dir / "summary.json"
    cached = _read_json(summary_path)
    if isinstance(cached, dict) and "mentioned_stocks" in cached and "registered_strategy" in cached:
        return cached

    transcript_data = _read_json(artifacts_dir / "transcript.json")
    ocr_data = _read_json(artifacts_dir / "ocr.json")
    if not isinstance(transcript_data, dict) and not isinstance(ocr_data, dict):
        return None

    segments = (transcript_data or {}).get("segments") or []
    transcript_text = " ".join(str(s.get("text") or "").strip() for s in segments if s.get("text")).strip()

    ocr_lines = []
    seen_lines = set()
    for frame in (ocr_data or {}).get("frames") or []:
        for pred in frame.get("predictions") or []:
            text = str(pred.get("text") or "").strip()
            score = float(pred.get("score") or 0.0)
            key = text.lower()
            if text and len(text) >= 3 and score >= 0.65 and key not in seen_lines:
                seen_lines.add(key)
                ocr_lines.append({"text": text, "score": round(score, 3)})

    ocr_lines.sort(key=lambda item: -item["score"])
    ocr_text = " ".join(item["text"] for item in ocr_lines)
    combined_text = f"{ocr_text}\n{transcript_text}".strip()
    lower = combined_text.lower()

    matched_strategy = None
    if (
        "agp123r" in lower
        or "agpro" in lower
        or ("1-2-3" in lower and "reversal" in lower)
        or ("pivot left" in lower and "atr length" in lower)
    ):
        matched_strategy = {
            "key": "agp123r",
            "label": "AGP123R 1-2-3 Reversal Map (Approx)",
            "paper_trading_status": "Connected in Paper Auto-Trade (shadow mode by default)",
        }
    elif "msfg" in lower or "market state fear" in lower or "fear & g" in lower:
        matched_strategy = {
            "key": "msfg_bubble_v1",
            "label": "MSFG Bubble V1 (Market State Fear & Greed, Approx)",
            "paper_trading_status": "Selectable on Chart as MSFG Bubble V1",
        }
    elif "bullish flag" in lower or "bull flag" in lower:
        matched_strategy = {
            "key": "bull_flag",
            "label": "Bull flag",
            "paper_trading_status": "Connected in Paper Auto-Trade",
        }
    elif "opening range" in lower or re.search(r"\borb\b", lower):
        matched_strategy = {
            "key": "orb",
            "label": "Opening range breakout",
            "paper_trading_status": "Connected in Paper Auto-Trade",
        }
    elif "20-day breakout" in lower or "20 day breakout" in lower or "20d breakout" in lower:
        matched_strategy = {
            "key": "breakout_20d",
            "label": "20-session breakout",
            "paper_trading_status": "Connected in Paper Auto-Trade",
        }
    elif "oversold" in lower:
        matched_strategy = {
            "key": "oversold_bounce",
            "label": "Oversold bounce",
            "paper_trading_status": "Connected in Paper Auto-Trade (shadow mode)",
        }

    from .analysis import classify_transcript

    classification = classify_transcript(combined_text, {})
    mentioned_stocks = _extract_mentioned_nse_stocks(combined_text)
    summary: Dict[str, Any] = {
        "auto_generated": True,
        "approval_status": "pending",
        "language": (transcript_data or {}).get("language"),
        "language_probability": (transcript_data or {}).get("language_probability"),
        "transcript_text": transcript_text,
        "ocr_highlights": [item["text"] for item in ocr_lines[:12]],
        "labels": classification.get("labels") or [],
        "direction": classification.get("direction"),
        "instrument": classification.get("instrument"),
        "entry": classification.get("entry"),
        "stop": classification.get("stop"),
        "target": classification.get("target"),
        "confidence": classification.get("confidence"),
        "matched_strategy": matched_strategy,
        "registered_strategy": None,
        "registered_indicator": None,
        "mentioned_stocks": mentioned_stocks,
        "pending_ocr_lines": ocr_lines[:30],
        "uncertainties": (transcript_data or {}).get("uncertainties") or [],
    }
    try:
        summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return summary


def _append_approval_history(
    summary: Dict[str, Any],
    *,
    decision: str,
    reason: Optional[str],
    decided_by: Optional[str],
    timestamp: str,
) -> List[Dict[str, Any]]:
    history = list(summary.get("approval_history") or [])
    history.append(
        {
            "decision": decision,
            "reason": reason or "",
            "decided_by": decided_by or "operator",
            "at": timestamp,
            "paper_execution_allowed": False,
            "execution_mode": "shadow",
        }
    )
    return history


def _clean_reason(reason: Optional[str]) -> Optional[str]:
    if reason is None:
        return None
    if not isinstance(reason, str):
        raise ValueError("invalid_reason")
    cleaned = reason.strip()
    if len(cleaned) > 500:
        raise ValueError("reason_too_long")
    return cleaned or None


def approve_extraction(
    source_id: str,
    store_root: Path,
    *,
    reason: Optional[str] = None,
    decided_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Apply extracted strategy/indicator as shadow-only draft after explicit approval."""
    cleaned_reason = _clean_reason(reason)
    out_dir = _extraction_dir(source_id, store_root)
    artifacts_dir = out_dir / "output"
    summary_path = artifacts_dir / "summary.json"
    summary = _build_auto_summary(artifacts_dir, source_id=source_id, store_root=store_root)
    if not summary:
        raise FileNotFoundError("no extraction summary available")
    if summary.get("approval_status") == "approved":
        return summary

    ocr_lines = summary.get("pending_ocr_lines") or [{"text": t, "score": 0.9} for t in summary.get("ocr_highlights") or []]
    combined_text = " ".join(
        [item.get("text", "") for item in ocr_lines] + [summary.get("transcript_text") or ""]
    )
    registered = _auto_register_assets(
        source_id,
        store_root,
        ocr_lines,
        combined_text,
        summary.get("matched_strategy"),
    )
    mentioned_stocks = summary.get("mentioned_stocks") or []
    if mentioned_stocks:
        _append_video_watchlist(source_id, mentioned_stocks)

    now_iso = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    summary["approval_status"] = "approved"
    summary["paper_execution_allowed"] = False
    summary["execution_mode"] = "shadow"
    summary["registered_strategy"] = registered["registered_strategy"]
    summary["registered_indicator"] = registered["registered_indicator"]
    summary["approved_at"] = now_iso
    summary["approved_by"] = decided_by or "operator"
    summary["decision_reason"] = cleaned_reason
    summary["approval_history"] = _append_approval_history(
        summary,
        decision="approved",
        reason=cleaned_reason,
        decided_by=decided_by,
        timestamp=now_iso,
    )
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def reject_extraction(
    source_id: str,
    store_root: Path,
    *,
    reason: Optional[str] = None,
    decided_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Mark an extracted video candidate as rejected without adding anything to trading setup."""
    cleaned_reason = _clean_reason(reason)
    out_dir = _extraction_dir(source_id, store_root)
    artifacts_dir = out_dir / "output"
    summary_path = artifacts_dir / "summary.json"
    summary = _build_auto_summary(artifacts_dir, source_id=source_id, store_root=store_root)
    if not summary:
        raise FileNotFoundError("no extraction summary available")
    now_iso = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    summary["approval_status"] = "rejected"
    summary["paper_execution_allowed"] = False
    summary["rejected_at"] = now_iso
    summary["rejected_by"] = decided_by or "operator"
    summary["decision_reason"] = cleaned_reason
    summary["approval_history"] = _append_approval_history(
        summary,
        decision="rejected",
        reason=cleaned_reason,
        decided_by=decided_by,
        timestamp=now_iso,
    )
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def get_extraction_status(source_id: str, store_root: Path) -> Dict[str, Any]:
    """Return status and available artifact metadata for a source's desktop extraction."""
    out_dir = _extraction_dir(source_id, store_root)
    artifacts_dir = out_dir / "output"
    available = _extractor_available()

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
        summary = _build_auto_summary(artifacts_dir, source_id=source_id, store_root=store_root)
        if summary:
            payload["summary"] = summary
    return payload
