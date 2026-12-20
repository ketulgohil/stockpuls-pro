from scripts.strategy_lab_probe import (
    comparable,
    differences,
    final_values,
    main,
    probe,
    resolve_symbol,
)


def test_last_readable_edit():
    rows = [("max", 24.0, 0.9), ("max", 22.0, 0.92)]
    assert final_values(rows) == {"max": 0.9}


def test_missing_and_wrong():
    assert differences({"hold": 0.05}, {"hold": 0.2, "min": 0.1}) == ["hold", "min"]
    assert differences({"min": 0.10}, {"min": 0.1}) == []


def test_ambiguous_latest_observation_is_omitted():
    rows = [
        ("max", 24.0, 0.90),
        ("max", 24.0, 0.92),
        ("min", 22.0, 0.10),
    ]
    assert final_values(rows) == {"min": 0.1}


def test_unreadable_value_is_omitted_and_surfaces_as_missing():
    rows = [("hold", 22.0, float("nan"))]
    assert final_values(rows) == {}
    assert differences({}, {"hold": 0.2}) == ["hold"]


def test_conflicting_market():
    assert resolve_symbol({"GOLD", "BTCUSD"}) is None
    assert resolve_symbol(set()) is None
    assert resolve_symbol({"GOLD"}) is None
    assert resolve_symbol({"BTCUSD"}) == "BTCUSD"


def test_missing_input(tmp_path):
    import pytest

    with pytest.raises(FileNotFoundError):
        probe(tmp_path / "missing.mp4", tmp_path)
    assert not (tmp_path / "run.json").exists()


def test_pair_identity():
    a = dict(os="Darwin", sha256="a" * 64, device="cpu")
    b = dict(a, os="Linux")
    assert comparable(a, b)
    assert not comparable(a, a)
    assert not comparable(a, dict(b, sha256="b" * 64))
    assert not comparable(a, dict(b, device="gpu"))


def _write_report(directory, os_name, values, **overrides):
    import json

    directory.mkdir(parents=True, exist_ok=True)
    (directory / "transcript.json").write_text(
        '{"segments":[{"start":0,"end":1,"text":"example"}]}', encoding="utf-8"
    )
    (directory / "ocr.json").write_text(
        json.dumps(
            {
                "frames": [{"seconds": 1.0, "path": "frames/frame.jpg"}],
                "ocr_observations": [
                    {
                        "label": "example",
                        "seconds": 1.0,
                        "value": 1.0,
                        "frame": "frames/frame.jpg",
                        "raw_text": "example 1",
                        "readable": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    frame = directory / "frames" / "frame.jpg"
    frame.parent.mkdir(exist_ok=True)
    frame.write_bytes(b"frame")
    report = {
        "os": os_name,
        "sha256": "a" * 64,
        "device": "cpu",
        "values": values,
        "symbol": None,
        "uncertainties": ["review required"],
        "transcript_path": "transcript.json",
        "ocr_path": "ocr.json",
        "frames": [{"seconds": 1.0, "path": "frames/frame.jpg"}],
        "approved": False,
    }
    report.update(overrides)
    path = directory / "run.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


def test_compare_matches_and_rejects_incomplete_or_invalid_reports(tmp_path, capsys):
    import json

    expected = tmp_path / "expected.json"
    expected.write_text(json.dumps({"max": 0.9}), encoding="utf-8")
    mac = _write_report(tmp_path / "mac", "Darwin", {"max": 0.9})
    linux = _write_report(tmp_path / "linux", "Linux", {"max": 0.9})
    assert main(["compare", str(mac), str(linux), str(expected)]) == 0
    assert "Darwin" in capsys.readouterr().out

    wrong = _write_report(tmp_path / "wrong", "Linux", {"max": 0.8})
    assert main(["compare", str(mac), str(wrong), str(expected)]) == 1
    output = capsys.readouterr().out
    assert "max" in output and "Linux" in output

    approved = _write_report(tmp_path / "approved", "Linux", {"max": 0.9}, approved=True)
    assert main(["compare", str(mac), str(approved), str(expected)]) == 2
    capsys.readouterr()

    missing_evidence = _write_report(
        tmp_path / "noevidence", "Linux", {"max": 0.9}, transcript_path="absent.json"
    )
    assert main(["compare", str(mac), str(missing_evidence), str(expected)]) == 2
    capsys.readouterr()

    assert main(["compare", str(mac), str(mac), str(expected)]) == 2
    capsys.readouterr()
    bad_expected = tmp_path / "bad-expected.json"
    bad_expected.write_text(json.dumps({"max": "0.9"}), encoding="utf-8")
    assert main(["compare", str(mac), str(linux), str(bad_expected)]) == 2
    capsys.readouterr()


def test_probe_writes_reviewable_report_from_local_extractors(tmp_path, monkeypatch):
    import hashlib
    import json
    import os
    import platform
    import stat
    import sys
    import types

    source = tmp_path / "sample.mp4"
    source.write_bytes(b"fake video bytes")
    output = tmp_path / "run"

    video_module = types.ModuleType("scripts.strategy_lab_video")

    def extract_video_evidence(input_path, output_path):
        assert input_path == source
        assert output_path == output
        return {
            "ocr_observations": [
                {"label": "max", "seconds": 22.0, "value": 0.92, "readable": True},
                {"label": "max", "seconds": 24.0, "value": 0.90, "readable": True},
                {"label": "hold", "seconds": 24.0, "value": None, "readable": False},
            ],
            "symbol_candidates": ["GOLD", "BTCUSD"],
            "uncertainties": ["hold setting was unreadable"],
            "frames": [{"seconds": 24.0, "path": "frames/024.jpg"}],
            "metadata": {
                "width": 720,
                "height": 1280,
                "fps": 30.0,
                "duration_seconds": 54.4,
            },
            "metrics": {"elapsed_seconds": 1.0},
            "tool_versions": {"ocr": "test"},
        }

    video_module.extract_video_evidence = extract_video_evidence

    audio_module = types.ModuleType("scripts.strategy_lab_audio")

    def transcribe_evidence(input_path, output_path, model_name=None, **kwargs):
        assert input_path == source
        assert output_path == output
        assert kwargs == {"allow_existing_output": True}
        return {
            "transcript_path": "transcript.json",
            "segments": [],
            "language": "hi",
            "language_probability": 1.0,
            "trading_terms": [],
            "numbers": [],
            "uncertainties": ["speech has no verified reference"],
            "model": {"name": "test", "device": "cpu", "compute_type": "int8"},
            "tool_versions": {"whisper": "test"},
            "metrics": {"elapsed_seconds": 2.0},
        }

    audio_module.transcribe_evidence = transcribe_evidence
    monkeypatch.setitem(sys.modules, "scripts.strategy_lab_video", video_module)
    monkeypatch.setitem(sys.modules, "scripts.strategy_lab_audio", audio_module)

    probe(source, output)

    report = json.loads((output / "run.json").read_text(encoding="utf-8"))
    assert report["os"] == platform.system()
    assert report["sha256"] == hashlib.sha256(b"fake video bytes").hexdigest()
    assert report["device"] == "cpu"
    assert report["values"] == {"max": 0.9}
    assert report["symbol"] is None
    assert "hold setting was unreadable" in report["uncertainties"]
    assert "speech has no verified reference" in report["uncertainties"]
    assert any("conflicting visible candidates" in item for item in report["uncertainties"])
    assert report["transcript_path"] == "transcript.json"
    assert report["frames"] == [{"seconds": 24.0, "path": "frames/024.jpg"}]
    assert report["approved"] is False
    metrics = json.loads((output / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["video"] == {"elapsed_seconds": 1.0}
    assert metrics["audio"] == {"elapsed_seconds": 2.0}
    assert metrics["video_metadata"]["width"] == 720
    assert metrics["audio_model"]["name"] == "test"
    if os.name == "posix":
        assert stat.S_IMODE(output.stat().st_mode) == 0o700
        assert stat.S_IMODE((output / "run.json").stat().st_mode) == 0o600
        assert stat.S_IMODE((output / "metrics.json").stat().st_mode) == 0o600


def test_compare_requires_timestamped_evidence(tmp_path):
    expected = tmp_path / "expected.json"
    expected.write_text('{"example":1}')
    mac = _write_report(tmp_path / "mac", "Darwin", {"example": 1})
    linux = _write_report(tmp_path / "linux", "Linux", {"example": 1})
    args = ["compare", str(mac), str(linux), str(expected)]
    (linux.parent / "transcript.json").write_text("{}")
    assert main(args) == 2
    _write_report(linux.parent, "Linux", {"example": 1}, frames=[{"path":"frames/frame.jpg"}])
    assert main(args) == 2
    _write_report(linux.parent, "Linux", {"example": 1})
    (linux.parent / "frames/frame.jpg").write_bytes(b"")
    assert main(args) == 2


def test_probe_refuses_to_mix_runs(tmp_path):
    import pytest

    source = tmp_path / "clip.mp4"
    source.write_bytes(b"clip")
    with pytest.raises(FileExistsError):
        probe(source, tmp_path)


def test_probe_rejects_output_inside_repository(tmp_path):
    import pytest
    from pathlib import Path

    source = tmp_path / "clip.mp4"
    source.write_bytes(b"clip")
    output = (
        Path(__file__).resolve().parents[2]
        / ".strategy_lab_private_output_should_not_exist"
    )
    assert not output.exists()
    with pytest.raises(ValueError, match="outside the checkout"):
        probe(source, output)
    assert not output.exists()


def test_compare_requires_ocr_evidence(tmp_path):
    expected = tmp_path / "expected.json"
    expected.write_text('{"max":0.9}', encoding="utf-8")
    mac = _write_report(tmp_path / "mac", "Darwin", {"max": 0.9})
    linux = _write_report(tmp_path / "linux", "Linux", {"max": 0.9})
    (linux.parent / "ocr.json").unlink()
    assert main(["compare", str(mac), str(linux), str(expected)]) == 2


def test_extraction_modules_do_not_read_reference_answers():
    import ast
    from pathlib import Path

    from scripts import strategy_lab_audio, strategy_lab_video
    import scripts.strategy_lab_probe as probe_module

    for module in (probe_module, strategy_lab_video, strategy_lab_audio):
        source = Path(module.__file__).read_text(encoding="utf-8")
        assert "expected.json" not in source
    for module in (strategy_lab_audio, strategy_lab_video):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        imported.update(
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        )
        assert not any("strategy_lab_probe" in name for name in imported)


def test_compare_rejects_invalid_identity_evidence_and_reference(tmp_path, capsys):
    import json

    expected = tmp_path / "expected.json"
    expected.write_text(json.dumps({"max": 0.9}), encoding="utf-8")
    mac = _write_report(tmp_path / "base-mac", "Darwin", {"max": 0.9})
    linux = _write_report(tmp_path / "base-linux", "Linux", {"max": 0.9})

    invalid_pairs = [
        (
            "differing media",
            mac,
            _write_report(
                tmp_path / "other-media", "Linux", {"max": 0.9}, sha256="b" * 64
            ),
        ),
        (
            "absent digest",
            mac,
            _write_report(tmp_path / "no-digest", "Linux", {"max": 0.9}, sha256=""),
        ),
        (
            "non-cpu",
            mac,
            _write_report(
                tmp_path / "non-cpu", "Linux", {"max": 0.9}, device="cuda"
            ),
        ),
        (
            "wrong host",
            mac,
            _write_report(
                tmp_path / "wrong-host", "Windows", {"max": 0.9}
            ),
        ),
        (
            "swapped host order",
            linux,
            mac,
        ),
        (
            "approved report",
            mac,
            _write_report(
                tmp_path / "approved", "Linux", {"max": 0.9}, approved=True
            ),
        ),
        (
            "missing transcript evidence",
            mac,
            _write_report(
                tmp_path / "missing-transcript",
                "Linux",
                {"max": 0.9},
                transcript_path="absent.json",
            ),
        ),
    ]
    for name, first, second in invalid_pairs:
        assert (
            main(["compare", str(first), str(second), str(expected)]) == 2
        ), name
        capsys.readouterr()

    no_frame = _write_report(tmp_path / "no-frame", "Linux", {"max": 0.9})
    (no_frame.parent / "frames" / "frame.jpg").unlink()
    assert main(["compare", str(mac), str(no_frame), str(expected)]) == 2
    capsys.readouterr()

    escaping = _write_report(
        tmp_path / "escaping",
        "Linux",
        {"max": 0.9},
        transcript_path="../base-mac/transcript.json",
    )
    assert main(["compare", str(mac), str(escaping), str(expected)]) == 2
    capsys.readouterr()

    empty = tmp_path / "empty-expected.json"
    empty.write_text("{}", encoding="utf-8")
    assert main(["compare", str(mac), str(linux), str(empty)]) == 2
    capsys.readouterr()

    malformed = tmp_path / "malformed.json"
    malformed.write_text("{", encoding="utf-8")
    assert main(["compare", str(mac), str(linux), str(malformed)]) == 2
    capsys.readouterr()
