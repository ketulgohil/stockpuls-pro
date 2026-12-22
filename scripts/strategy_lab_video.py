"""Offline CPU video evidence for the controlled Phase 0 portrait reel."""

from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import subprocess
import time

import imageio_ffmpeg


CANONICAL_LABELS = (
    "Pivot Left Bars",
    "Pivot Right Bars",
    "ATR Length",
    "Minimum P1-P2 Leg ATR",
    "Minimum Point 3 Hold ATR",
    "Minimum P3 Retracement",
    "Maximum P3 Retracement",
    "Maximum Structure Age",
)
_LABELS = {
    label: re.compile(r"\s*".join(label.split()) + r"(?:\s+(.+))?", re.I)
    for label in CANONICAL_LABELS
}


def resolve_ffmpeg() -> str:
    exe = os.getenv("STRATEGY_LAB_FFMPEG") or imageio_ffmpeg.get_ffmpeg_exe()
    path = shutil.which(exe)
    if not path:
        raise RuntimeError(f"FFmpeg unavailable: {exe}")
    return path


def parse_ffmpeg_metadata(header: str) -> dict:
    duration = re.search(r"Duration: (\d+):(\d+):([\d.]+)", header)
    stream = re.search(r"Video: .*?\b([1-9]\d*)x([1-9]\d*)\b.*? ([\d.]+) fps", header)
    if not duration or not stream:
        raise ValueError("Missing video dimensions, frame rate or duration")
    hours, minutes, seconds = map(float, duration.groups())
    return {
        "width": int(stream[1]), "height": int(stream[2]),
        "duration_seconds": hours * 3600 + minutes * 60 + seconds,
        "fps": float(stream[3]),
    }


def select_frame_timestamps(duration: float) -> list[dict]:
    times = {t: "overview" for t in range(0, math.ceil(duration), 2)}
    for window in (range(80, 87), range(98, 122)):
        times.update({i / 5: "settings_edit" for i in window if i / 5 < duration})
    return [{"seconds": t, "kind": times[t]} for t in sorted(times)]


def match_canonical_label(text: str) -> str | None:
    return next((k for k, v in _LABELS.items() if v.fullmatch(text.strip())), None)


def parse_numeric_value(text: str) -> float | None:
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text.strip()):
        number = float(text)
        if math.isfinite(number):
            return number
    return None


def _center_y(item):
    return sum(y for _, y in item["box"]) / 4


def extract_settings_observations(predictions, seconds, frame):
    """Pair rows in source coordinates. The photographed panel slopes upward."""
    rows = []
    for item in sorted(predictions, key=_center_y):
        label = match_canonical_label(item["text"])
        if not label:
            continue
        inline = _LABELS[label].fullmatch(item["text"].strip())[1]
        values = [inline] if inline else []
        right = max(x for x, _ in item["box"])
        confident = item["score"] >= 0.8
        for other in sorted(predictions, key=lambda p: p["box"][0][0]):
            gap = other["box"][0][0] - right
            dy = _center_y(other) - _center_y(item)
            if 0 <= gap <= 140 and -20 <= dy <= 12:
                values.append(other["text"])
                confident &= other["score"] >= 0.8
        value = parse_numeric_value(values[0]) if confident and len(values) == 1 else None
        rows.append({
            "label": label, "seconds": seconds, "value": value,
            "raw_text": " ".join([label, *values]), "frame": frame,
            "readable": value is not None,
        })
    return rows


def extract_symbol_candidates(texts):
    symbols = set()
    for text in texts:
        visible = re.sub(r"#\s*\w+", "", text.upper())
        if re.search(r"\bGOLD(?:INDICATOR)?\b", visible):
            symbols.add("GOLD")
        if re.search(r"\bBTC\s*/?\s*USD\b|\bBITCOIN[\s/]*U\.?S\.?\s*DOLLAR\b", visible):
            symbols.add("BTCUSD")
    return sorted(symbols)


def summarize_uncertainties(observations, symbols):
    notes = []
    for label in CANONICAL_LABELS:
        rows = [r for r in observations if r["label"] == label]
        if not rows:
            notes.append(f"Missing: {label}")
        elif any(not r["readable"] for r in rows):
            notes.append(f"Unreadable or ambiguous observations: {label}")
        if len({r["value"] for r in rows if r["readable"]}) > 1:
            notes.append(f"Changing readings: {label}; review edits and OCR.")
    if not symbols:
        notes.append("No symbol evidence")
    elif len(symbols) > 1:
        notes.append("Conflicting symbols: " + ", ".join(symbols))
    return notes


def _create_ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1)


def _recognize(engine, image, settings):
    import cv2

    top, scale = 0, 1
    if settings:
        top, scale = 275, 3
        image = cv2.resize(image[top:700, :400], None, fx=scale, fy=scale,
                           interpolation=cv2.INTER_CUBIC)
    # Normalize for OCR across engine versions: grayscale + threshold
    # yields clean black-on-white text that older rapidocr builds read
    # more reliably than raw BGR pixels.
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    result, _ = engine(binary, use_cls=False)
    return [
        {"text": text, "score": float(score),
         "box": [[x / scale, top + y / scale] for x, y in box]}
        for box, text, score in result or []
    ]


def output_size_bytes(directory: Path) -> int:
    return sum(p.stat().st_size for p in directory.rglob("*") if p.is_file())


def peak_rss_bytes() -> int:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss if platform.system() == "Darwin" else rss * 1024


def _prepare_private_output(output: Path) -> Path:
    output = Path(output)
    repository = Path(__file__).resolve().parents[1]
    if output.resolve().is_relative_to(repository):
        raise ValueError(
            "Strategy Lab private files must be outside the repository: "
            f"{output.resolve()}"
        )
    if output.is_symlink():
        raise ValueError(f"Output directory must not be a symlink: {output}")
    if output.exists():
        if not output.is_dir():
            raise FileExistsError(f"Output path is not a directory: {output}")
        if any(output.iterdir()):
            raise FileExistsError("Use an empty output directory for each run")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    output.chmod(0o700)
    return output


def extract_video_evidence(source: Path, output: Path) -> dict:
    if not source.is_file():
        raise FileNotFoundError(source)
    output = _prepare_private_output(output)
    start = time.perf_counter()
    import cv2

    exe = resolve_ffmpeg()
    base = [exe, "-nostdin", "-hide_banner", "-protocol_whitelist", "file"]
    header = subprocess.run([*base, "-i", str(source.resolve())],
                            capture_output=True, text=True).stderr
    metadata = parse_ffmpeg_metadata(header)
    engine = _create_ocr_engine()
    frames_dir = output / "frames"
    frames_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    frames_dir.chmod(0o700)
    frames = select_frame_timestamps(metadata["duration_seconds"])
    raw, observations = [], []
    symbols = set()
    for frame in frames:
        seconds = frame["seconds"]
        frame["path"] = f"frames/frame_{seconds:07.2f}.png"
        path = output / frame["path"]
        subprocess.run([*base, "-loglevel", "error", "-ss", str(seconds),
                        "-i", str(source.resolve()), "-frames:v", "1", "-y", str(path)],
                       check=True)
        path.chmod(0o600)
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"No frame at {seconds}s")
        crop = frame["kind"] == "settings_edit" and image.shape[:2] == (1280, 720)
        predictions = _recognize(engine, image, crop)
        candidates = extract_symbol_candidates(p["text"] for p in predictions)
        symbols.update(candidates)
        raw.append({**frame, "settings_crop": crop, "predictions": predictions,
                    "symbol_candidates": candidates})
        observations.extend(extract_settings_observations(predictions, seconds, frame["path"]))

    ocr = output / "ocr.json"
    ocr.write_text(
        json.dumps({"frames": raw, "ocr_observations": observations}),
        encoding="utf-8",
    )
    ocr.chmod(0o600)
    versions = {name: version(name) for name in
                ("imageio-ffmpeg", "rapidocr-onnxruntime", "onnxruntime", "numpy")}
    versions["opencv"] = cv2.__version__
    versions["ffmpeg"] = subprocess.check_output([exe, "-version"], text=True).splitlines()[0]
    return {
        "metadata": metadata, "frames": frames, "ocr_observations": observations,
        "symbol_candidates": sorted(symbols),
        "uncertainties": summarize_uncertainties(observations, sorted(symbols)),
        "tool_versions": versions,
        "metrics": {"elapsed_seconds": time.perf_counter() - start,
                    "peak_rss_bytes": peak_rss_bytes(),
                    "output_bytes": output_size_bytes(frames_dir) + ocr.stat().st_size},
    }
