"""Disposable local feasibility probe for Strategy Lab Phase 0."""

from decimal import Decimal, InvalidOperation
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sys


def _normalized(value: object) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        normalized = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not normalized.is_finite():
        return None
    return normalized.normalize()


def final_values(rows: list[tuple[str, float, float]]) -> dict[str, float]:
    """Return each label's last readable value, omitting ambiguous latest edits."""
    by_label: dict[str, list[tuple[float, Decimal]]] = {}
    for label, seconds, value in rows:
        if not isinstance(label, str) or not label:
            continue
        if not math.isfinite(seconds):
            continue
        normalized = _normalized(value)
        if normalized is None:
            continue
        by_label.setdefault(label, []).append((float(seconds), normalized))

    result: dict[str, float] = {}
    for label, observations in by_label.items():
        latest = max(seconds for seconds, _ in observations)
        latest_values = {value for seconds, value in observations if seconds == latest}
        if len(latest_values) == 1:
            result[label] = float(next(iter(latest_values)))
    return result


def differences(actual: dict[str, float], expected: dict[str, float]) -> list[str]:
    """Return sorted expected labels that are missing or differ from actual."""
    mismatched: list[str] = []
    for label in sorted(expected):
        expected_value = _normalized(expected[label])
        actual_value = _normalized(actual.get(label)) if label in actual else None
        if (
            expected_value is None
            or actual_value is None
            or actual_value != expected_value
        ):
            mismatched.append(label)
    return mismatched


def resolve_symbol(candidates: set[str]) -> str | None:
    """Return the only unambiguous market symbol, leaving GOLD overlay-only unresolved."""
    normalized = {
        str(candidate).strip().upper()
        for candidate in candidates
        if str(candidate).strip()
    }
    if len(normalized) != 1 or normalized == {"GOLD"}:
        return None
    return next(iter(normalized))


def _valid_digest(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdefABCDEF" for character in value)
    )


def comparable(a: dict, b: dict) -> bool:
    """Return whether two reports identify a macOS/Linux CPU pair on one file."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    if a.get("device") != "cpu" or b.get("device") != "cpu":
        return False
    sha_a = a.get("sha256")
    sha_b = b.get("sha256")
    if not _valid_digest(sha_a) or not _valid_digest(sha_b):
        return False
    if sha_a.lower() != sha_b.lower():
        return False
    return {a.get("os"), b.get("os")} == {"Darwin", "Linux"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: dict) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.chmod(0o600)
    os.replace(temporary, path)


def probe(source: Path, output: Path) -> None:
    """Run local CPU extraction and write reviewable evidence beneath output."""
    source = Path(source)
    output = Path(output)
    if not source.is_file():
        raise FileNotFoundError(str(source))
    if output.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Choose a private output directory outside the checkout")
    if output.is_symlink():
        raise ValueError(f"Output directory must not be a symlink: {output}")
    if output.exists():
        if not output.is_dir():
            raise FileExistsError(f"Output path is not a directory: {output}")
        if any(output.iterdir()):
            raise FileExistsError("Use an empty output directory for each run")

    from scripts.strategy_lab_audio import transcribe_evidence
    from scripts.strategy_lab_video import extract_video_evidence

    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    output.chmod(0o700)
    source_sha256 = _sha256(source)

    video = extract_video_evidence(source, output)
    audio = transcribe_evidence(
        source, output, allow_existing_output=True
    )

    observations = video.get("ocr_observations", [])
    rows = [
        (observation["label"], float(observation["seconds"]), observation["value"])
        for observation in observations
        if observation.get("readable", True) and observation.get("value") is not None
    ]
    values = final_values(rows)

    candidates = {
        str(candidate).strip().upper()
        for candidate in video.get("symbol_candidates", [])
        if str(candidate).strip()
    }
    symbol = resolve_symbol(candidates)

    uncertainties: list[str] = []
    for source_list in (video.get("uncertainties", []), audio.get("uncertainties", [])):
        for item in source_list:
            text = str(item).strip()
            if text and text not in uncertainties:
                uncertainties.append(text)
    if symbol is None:
        if len(candidates) > 1:
            listed = ", ".join(sorted(candidates))
            uncertainties.append(
                f"Instrument unresolved: conflicting visible candidates: {listed}"
            )
        elif candidates:
            listed = ", ".join(sorted(candidates))
            uncertainties.append(
                f"Instrument unresolved: ambiguous visible candidate: {listed}"
            )
        else:
            uncertainties.append("Instrument unresolved: no visible symbol candidates")
    uncertainties.append("Human review required; report is unapproved")

    run = {
        "os": platform.system(),
        "sha256": source_sha256,
        "device": audio["model"]["device"],
        "values": values,
        "symbol": symbol,
        "uncertainties": uncertainties,
        "transcript_path": audio["transcript_path"],
        "frames": video.get("frames", []),
        "approved": False,
    }
    if (output / "ocr.json").exists():
        run["ocr_path"] = "ocr.json"
    metrics = {
        "video": video.get("metrics", {}),
        "audio": audio.get("metrics", {}),
        "video_metadata": video.get("metadata", {}),
        "audio_model": audio.get("model", {}),
        "video_tool_versions": video.get("tool_versions", {}),
        "audio_tool_versions": audio.get("tool_versions", {}),
    }
    _write_json_atomic(output / "metrics.json", metrics)
    _write_json_atomic(output / "run.json", run)


def _load_json_object(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON report {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def _validate_values(values: object, source: str) -> None:
    if not isinstance(values, dict):
        raise ValueError(f"{source}: values must be an object")
    for label, value in values.items():
        if not isinstance(label, str) or not label:
            raise ValueError(f"{source}: value labels must be non-empty strings")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{source}: {label!r} must be a finite number")
        if not math.isfinite(value):
            raise ValueError(f"{source}: {label!r} must be a finite number")


def _evidence_file(report_path: Path, relative: object, field: str) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError(f"{report_path}: {field} evidence path is missing")
    relative_path = Path(relative)
    if relative_path.is_absolute():
        raise ValueError(f"{report_path}: {field} evidence must be relative")
    base = report_path.resolve().parent
    resolved = (base / relative_path).resolve()
    if not resolved.is_relative_to(base):
        raise ValueError(f"{report_path}: {field} evidence leaves report directory")
    if not resolved.is_file() or not resolved.stat().st_size:
        raise ValueError(f"{report_path}: {field} evidence is missing: {relative}")
    return resolved


def _timestamp(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _validate_report(report: dict, report_path: Path, expected_os: str) -> None:
    if report.get("approved") is not False:
        raise ValueError(f"{report_path}: report must remain unapproved")
    if report.get("os") != expected_os:
        raise ValueError(f"{report_path}: expected os {expected_os!r}")
    if report.get("device") != "cpu":
        raise ValueError(f"{report_path}: report must come from CPU extraction")
    if not _valid_digest(report.get("sha256")):
        raise ValueError(f"{report_path}: a valid SHA-256 digest is required")
    _validate_values(report.get("values"), str(report_path))
    transcript = _evidence_file(report_path, report.get("transcript_path"), "transcript")
    segments = _load_json_object(transcript).get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError(f"{report_path}: missing transcript segments")
    for segment in segments:
        if not (
            isinstance(segment, dict)
            and _timestamp(segment.get("start"))
            and _timestamp(segment.get("end"))
            and segment["end"] > segment["start"]
            and isinstance(segment.get("text"), str)
            and segment["text"].strip()
        ):
            raise ValueError(f"{report_path}: invalid transcript segment")

    frames = report.get("frames")
    if not isinstance(frames, list) or not frames:
        raise ValueError(f"{report_path}: frame evidence is missing")
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict) or not _timestamp(frame.get("seconds")):
            raise ValueError(f"{report_path}: frame {index} is malformed")
        _evidence_file(report_path, frame.get("path"), f"frame {index}")
    ocr = _evidence_file(report_path, report.get("ocr_path"), "OCR")
    ocr_document = _load_json_object(ocr)
    if (
        not isinstance(ocr_document.get("frames"), list)
        or not ocr_document["frames"]
        or not isinstance(ocr_document.get("ocr_observations"), list)
        or not ocr_document["ocr_observations"]
    ):
        raise ValueError(f"{report_path}: OCR evidence is incomplete")


def _compare(mac_path: Path, linux_path: Path, expected_path: Path) -> int:
    mac_path = Path(mac_path)
    linux_path = Path(linux_path)
    expected_path = Path(expected_path)
    mac = _load_json_object(mac_path)
    linux = _load_json_object(linux_path)
    expected = _load_json_object(expected_path)
    if not expected:
        raise ValueError(f"{expected_path}: reference must not be empty")
    _validate_values(expected, str(expected_path))
    _validate_report(mac, mac_path, "Darwin")
    _validate_report(linux, linux_path, "Linux")
    if not comparable(mac, linux):
        raise ValueError("reports do not form a comparable macOS/Linux CPU pair")

    mac_differences = differences(mac["values"], expected)
    linux_differences = differences(linux["values"], expected)
    for report, mismatched in ((mac, mac_differences), (linux, linux_differences)):
        listed = ", ".join(mismatched) if mismatched else "none"
        print(f"{report['os']} differences: {listed}")
    return 1 if mac_differences or linux_differences else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Strategy Lab feasibility probe")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract", help="Extract reviewable evidence")
    extract.add_argument("input", type=Path)
    extract.add_argument("output", type=Path)
    compare = subparsers.add_parser(
        "compare", help="Compare macOS and Linux host reports"
    )
    compare.add_argument("mac", type=Path)
    compare.add_argument("linux", type=Path)
    compare.add_argument("expected", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "extract":
        try:
            probe(args.input, args.output)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(f"Wrote {args.output / 'run.json'}")
        return 0
    if args.command == "compare":
        try:
            return _compare(args.mac, args.linux, args.expected)
        except (OSError, ValueError, OverflowError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
