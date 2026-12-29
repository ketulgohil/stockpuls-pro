"""Gemini API-backed video extraction for Strategy Lab (cloud/Railway friendly).

Produces the same artifact layout as scripts/strategy_lab_probe.py extract:
  - <artifacts_dir>/transcript.json
  - <artifacts_dir>/ocr.json
  - <artifacts_dir>/run.json

So desktop_extract.py's summary, approval, and rejection flows work unchanged.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = REPO_ROOT / "data" / "gemini_config.json"

DEFAULT_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash")
MIME_BY_EXT = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".avi": "video/x-msvideo",
}

EXTRACTION_PROMPT = """Analyze this trading / stock market video carefully.
Extract:
1. Full spoken transcript (in the original language, or concise English translation if mixed Hindi/English so strategy rules stay clear).
2. Important visible on-screen text (indicator names, strategy names, chart settings/parameters, stock/index ticker symbols, timeframes, entry/stop/target prices, labels).
3. Any uncertainties or unreadable chart values.

Return ONLY valid JSON with this exact shape:
{
  "language": "en",
  "transcript_text": "...",
  "ocr_highlights": ["...", "..."],
  "uncertainties": ["..."]
}"""


def get_gemini_api_key() -> Optional[str]:
    """Resolve Gemini API key: GEMINI_API_KEY env var first, then data/gemini_config.json."""
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        if CONFIG_PATH.is_file():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            cfg_key = str(data.get("api_key") or "").strip()
            if cfg_key:
                return cfg_key
    except (OSError, ValueError):
        pass
    return None


def is_gemini_extractor_available() -> bool:
    if not get_gemini_api_key():
        return False
    try:
        import google.genai  # noqa: F401
        return True
    except ImportError:
        return False


def _candidate_models() -> List[str]:
    override = os.getenv("STRATEGY_LAB_GEMINI_MODEL", "").strip()
    if override:
        return [override, *[m for m in DEFAULT_MODELS if m != override]]
    return list(DEFAULT_MODELS)


def _extract_json_object(text: str) -> Dict[str, Any]:
    raw = text.strip()
    # Strip optional markdown code fences
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```$", "", raw).strip()
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(raw[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Gemini response did not contain a valid JSON object")


def _wait_for_file_active(client: Any, uploaded: Any, timeout_seconds: int = 180) -> Any:
    deadline = time.monotonic() + timeout_seconds
    current = uploaded
    while True:
        state = getattr(current, "state", None)
        state_name = getattr(state, "name", None) or str(state or "").upper()
        if state_name == "ACTIVE":
            return current
        if state_name == "FAILED":
            raise RuntimeError(f"Gemini file processing failed for {getattr(current, 'name', 'upload')}")
        if time.monotonic() >= deadline:
            raise TimeoutError("Timed out waiting for Gemini to process uploaded video")
        time.sleep(2)
        current = client.files.get(name=current.name)


def run_gemini_extraction(input_path: Path, artifacts_dir: Path) -> Dict[str, Any]:
    """Run Gemini video extraction and write compatible Strategy Lab artifacts."""
    api_key = get_gemini_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    from google import genai
    from google.genai import types

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    mime_type = MIME_BY_EXT.get(input_path.suffix.lower(), "video/mp4")
    client = genai.Client(api_key=api_key)

    print(f"[gemini_extract] Uploading {input_path.name} ({input_path.stat().st_size} bytes, {mime_type})...")
    uploaded = client.files.upload(
        file=str(input_path),
        config=types.UploadFileConfig(mime_type=mime_type, display_name=input_path.name),
    )
    try:
        active_file = _wait_for_file_active(client, uploaded)
        last_error: Optional[Exception] = None
        response = None
        used_model = None

        for model in _candidate_models():
            try:
                print(f"[gemini_extract] Analyzing with {model}...")
                response = client.models.generate_content(
                    model=model,
                    contents=[active_file, EXTRACTION_PROMPT],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.1,
                    ),
                )
                used_model = model
                break
            except Exception as exc:
                last_error = exc
                msg = str(exc)
                print(f"[gemini_extract] {model} failed: {msg}")
                if not any(code in msg for code in ("404", "429", "503", "UNAVAILABLE", "NOT_FOUND")):
                    raise

        if response is None or used_model is None:
            raise RuntimeError(f"All Gemini models failed: {last_error}")

        payload = _extract_json_object(response.text or "")
    finally:
        try:
            client.files.delete(name=uploaded.name)
        except Exception:
            pass

    language = str(payload.get("language") or "en").strip() or "en"
    transcript_text = str(payload.get("transcript_text") or "").strip()
    raw_highlights = payload.get("ocr_highlights") or []
    highlights = [str(item).strip() for item in raw_highlights if str(item).strip()]
    raw_uncertainties = payload.get("uncertainties") or []
    uncertainties = [str(item).strip() for item in raw_uncertainties if str(item).strip()]

    transcript_json = {
        "engine": "gemini-api",
        "model": used_model,
        "language": language,
        "language_probability": 1.0,
        "segments": [{"start": 0.0, "end": 0.0, "text": transcript_text}] if transcript_text else [],
        "uncertainties": uncertainties,
    }
    ocr_json = {
        "engine": "gemini-api",
        "model": used_model,
        "frames": [
            {
                "index": 0,
                "predictions": [{"text": text, "score": 0.9} for text in highlights],
            }
        ],
    }
    run_json = {
        "device": f"gemini:{used_model}",
        "engine": "gemini-api",
        "model": used_model,
        "frames": [],
        "completed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }

    (artifacts_dir / "transcript.json").write_text(
        json.dumps(transcript_json, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (artifacts_dir / "ocr.json").write_text(
        json.dumps(ocr_json, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (artifacts_dir / "run.json").write_text(
        json.dumps(run_json, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"[gemini_extract] Complete via {used_model}: "
        f"{len(transcript_text)} chars transcript, {len(highlights)} OCR highlights."
    )
    return run_json


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Extract trading strategy info from video via Gemini API")
    parser.add_argument("input_path", type=Path)
    parser.add_argument("artifacts_dir", type=Path)
    args = parser.parse_args(argv)
    run_gemini_extraction(args.input_path, args.artifacts_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
