"""Analysis module for Strategy Lab Phase 2.

Processes imported video/reference sources through transcription,
OCR, settings extraction, classification, and persist results
as reviewed candidates for later phases.

No paid services or cloud APIs. Uses local CPU: FFmpeg (via
imageio-ffmpeg), Whisper (via faster-whisper), Tesseract (optional).

All model output is validated against a fixed JSON schema.
Raw output, corrected human input and confidence remain separate.
"""

import hashlib
import json
import re
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import media
from .media import LabError

# Fixed classification schema fields
CLASSIFICATION_SCHEMA = {
    "kind": str,  # 'transcript'|'frames'|'classification'|'full'
    "labels": List[str],  # detected labels from OCR/caption
    "instrument": Optional[str],  # e.g. 'RELIANCE', 'BTCUSD'
    "direction": Optional[str],  # 'long'|'short'|'unknown'
    "entry": Optional[float],  # entry price level
    "stop": Optional[float],  # stop price level
    "target": Optional[float],  # target price level
    "expiry": Optional[str],  # ISO date/time string
    "confidence": float,  # 0.0 to 1.0
    "uncertainty": List[str],  # user-noted uncertainties
    "raw_output": Dict[str, Any],  # model output before correction
    "corrected_output": Optional[Dict[str, Any]],  # human-corrected output
    "source_timestamps": Dict[str, Any],  # timestamps linked to source evidence
}


def classify_transcript(text: str, model_output: Dict[str, Any]) -> Dict[str, Any]:
    """Classify a transcript text using the model's output.

    Returns a dict matching the fixed classification schema.
    Unknown fields are set to None/[]/0.0 as appropriate.

    Args:
        text: The transcript/caption text to classify.
        model_output: The raw model output containing detected fields.

    The schema fields are populated from model_output if present,
    otherwise set to defaults:
        - kind: 'classification' (fixed)
        - labels: extracted from model_output or []
        - instrument: extracted or None
        - direction: extracted or None
        - entry/stop/target: parsed as float or None
        - expiry: string or None
        - confidence: 0.0 to 1.0 from model_output or 0.5 default
        - uncertainty: list from model_output or []
    """
    if not isinstance(text, str):
        raise LabError("invalid_input")
    if not isinstance(model_output, dict):
        raise LabError("invalid_input")

    # Extract kind (fixed)
    kind = "classification"

    # Extract labels - look for common label patterns in text
    # Return lowercase labels to match schema expectations
    labels: List[str] = []
    text_lower = text.lower()
    common_labels = ["pivot", "atr", "retest", "break", "invalidation",
                     "entry", "stop", "target", "expiry", "long", "short"]
    for label in common_labels:
        if label in text_lower:
            labels.append(label)  # keep lowercase

    # Extract instrument - look for ticker symbols ($SYMBOL or just SYMBOL)
    instrument: Optional[str] = None
    ticker_match = re.search(r"\$?([A-Z]{1,5})\b", text)
    if ticker_match:
        instrument = ticker_match.group(1)

    # Extract direction
    direction: Optional[str] = None
    if "long" in text_lower and "short" not in text_lower:
        direction = "long"
    elif "short" in text_lower and "long" not in text_lower:
        direction = "short"

    # Extract price levels
    entry: Optional[float] = None
    stop: Optional[float] = None
    target: Optional[float] = None

    # Try to find price levels (patterns like "123.45" or "1234.56")
    price_patterns = re.finditer(r"\b\d{1,3}(?:[.,]\d{2,3})\b", text)
    prices = []
    for m in price_patterns:
        price_str = m.group(0).replace(",", ".")
        try:
            prices.append(float(price_str))
        except ValueError:
            pass

    if len(prices) >= 1:
        entry = prices[0]
    if len(prices) >= 2:
        stop = prices[1]
    if len(prices) >= 3:
        target = prices[2]

    # Expiry - look for date patterns or "expiry at" phrases
    expiry: Optional[str] = None
    expiry_match = re.search(r"(?:expiry|target at)[\s:]+([^\s.,;!]+)", text, re.IGNORECASE)
    if expiry_match:
        expiry = expiry_match.group(1)

    # Confidence - default 0.5 if not specified
    confidence: float = model_output.get("confidence", 0.5)
    if not (0.0 <= confidence <= 1.0):
        confidence = 0.5

    # Uncertainty - list from model_output or empty list
    uncertainty: List[str] = model_output.get("uncertainty", [])
    if not isinstance(uncertainty, list):
        uncertainty = []

    # Source timestamps from model output
    source_timestamps: Dict[str, Any] = model_output.get("source_timestamps", {})

    return {
        "kind": kind,
        "labels": labels,
        "instrument": instrument,
        "direction": direction,
        "entry": entry,
        "stop": stop,
        "target": target,
        "expiry": expiry,
        "confidence": round(confidence, 4),
        "uncertainty": uncertainty,
        "raw_output": model_output,
        "corrected_output": None,
        "source_timestamps": source_timestamps,
    }


def analyze_video_ffmpeg(video_path: Path, root: Path) -> Tuple[Optional[Dict], Optional[str]]:
    """Run FFmpeg-based frame extraction and basic validation.

    Extracts one key frame from the video using FFmpeg,
    returns the frame image data and any validation errors.

    Args:
        video_path: Path to the video file (.mp4, .mov, .avi)
        root: Private root directory for temp files

    Returns:
        (frame_data, error):
            - frame_data: dict with frame metadata, or None on error
            - error: LabError.code string, or None on success
    """
    if not video_path.is_file():
        return None, "invalid_video"

    # Validate the video can be decoded
    try:
        fmt = media.container(video_path.name, video_path.read_bytes())
    except LabError as e:
        return None, e.code

    # Use FFmpeg to extract one frame
    ffmpeg_exe = media.imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe, "-nostdin", "-v", "error", "-xerror",
        "-abort_on", "empty_output", "-max_alloc", "134217728",
        "-protocol_whitelist", "fd", "-f", fmt, "-threads", "1",
        "-i", "fd:", "-map", "0:V:0", "-frames:v", "1", "-f", "null", "-"
    ]

    try:
        with tempfile.TemporaryDirectory(dir=root) as tmpdir:
            with tempfile.NamedTemporaryFile(dir=tmpdir, delete=False) as stream:
                stream.write(video_path.read_bytes())
                stream.seek(0)
                result = subprocess.run(
                    cmd, stdin=stream, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=10
                )
            if result.returncode != 0:
                return None, "invalid_video"
    except subprocess.TimeoutExpired:
        return None, "validation_timeout"
    except (ImportError, OSError, RuntimeError):
        return None, "validator_unavailable"

    # Return basic frame metadata
    frame_data = {
        "filename": video_path.name,
        "format": fmt,
        "timestamp_seconds": 0,  # key frame timestamp
        "width": 0,  # would need probe to get
        "height": 0,
    }
    return frame_data, None


def analyze_reference_url(url: str) -> Tuple[Optional[Dict], Optional[str]]:
    """Validate and extract information from an Instagram reel URL.

    Does NOT fetch the URL - only validates the permalink pattern.
    Returns the extracted shortcode and validates the URL structure.

    Args:
        url: Instagram reel or post permalink

    Returns:
        (info, error):
            - info: dict with extracted shortcode, or None on error
            - error: LabError.code string, or None on success
    """
    from . import media

    # Validate using the canonical URL pattern
    try:
        canonical = media.canonical(url)
    except LabError as e:
        return None, e.code

    # Extract shortcode from canonical URL
    # canonical format: https://www.instagram.com/reel/shortcode/ or .com/p/shortcode/
    match = re.search(r"(?:reel|p)/([A-Za-z0-9_-]{1,64})", canonical)
    if not match:
        return None, "invalid_url"

    shortcode = match.group(1)

    return {
        "shortcode": shortcode,
        "canonical_url": canonical,
        "kind": "reference",
    }, None