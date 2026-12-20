"""Offline tests for Strategy Lab local video/OCR extraction (Phase 0)."""

import ast
import json
import os
from pathlib import Path
import stat
import subprocess

import pytest

from scripts import strategy_lab_video as video
from scripts.strategy_lab_probe import final_values


def _pred(x0, y0, x1, y1, text, score=0.95):
    return {
        "text": text,
        "score": score,
        "box": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
    }


FFMPEG_SAMPLE_METADATA = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'sample.mp4':
  Metadata:
    major_brand     : isom
  Duration: 00:00:54.40, start: 0.000000, bitrate: 1984 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(tv, bt709, progressive), 720x1280 [SAR 1:1 DAR 9:16], 1933 kb/s, 30 fps, 30 tbr, 15360 tbn (default)
  Stream #0:1[0x2](und): Audio: aac (HE-AAC) (mp4a / 0x6134706D), 44100 Hz, stereo, fltp, 48 kb/s (default)
At least one output file must be specified
"""


def test_canonical_labels_match_indicator_research_table():
    assert video.CANONICAL_LABELS == (
        "Pivot Left Bars",
        "Pivot Right Bars",
        "ATR Length",
        "Minimum P1-P2 Leg ATR",
        "Minimum Point 3 Hold ATR",
        "Minimum P3 Retracement",
        "Maximum P3 Retracement",
        "Maximum Structure Age",
    )


def test_resolve_ffmpeg_uses_bundled_binary(monkeypatch):
    monkeypatch.delenv("STRATEGY_LAB_FFMPEG", raising=False)
    assert Path(video.resolve_ffmpeg()).is_file()


def test_resolve_ffmpeg_prefers_env_override(tmp_path, monkeypatch):
    fake = tmp_path / "ffmpeg"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("STRATEGY_LAB_FFMPEG", str(fake))
    assert video.resolve_ffmpeg() == str(fake)


def test_resolve_ffmpeg_missing_binary_raises(monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_FFMPEG", "/nonexistent/ffmpeg")
    monkeypatch.setattr(
        video.imageio_ffmpeg, "get_ffmpeg_exe", lambda: "/also/missing/ffmpeg"
    )
    with pytest.raises(RuntimeError):
        video.resolve_ffmpeg()


def test_parse_ffmpeg_metadata_reads_video_stream():
    assert video.parse_ffmpeg_metadata(FFMPEG_SAMPLE_METADATA) == {
        "width": 720,
        "height": 1280,
        "duration_seconds": 54.4,
        "fps": 30.0,
    }


def test_parse_ffmpeg_metadata_requires_video_fields():
    with pytest.raises(ValueError):
        video.parse_ffmpeg_metadata("Duration: 00:00:01.00")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Pivot Left Bars", "Pivot Left Bars"),
        ("Pivot LeftBars", "Pivot Left Bars"),
        ("Pivot Right Bars", "Pivot Right Bars"),
        ("PivotRight Bars", "Pivot Right Bars"),
        ("ATR Length", "ATR Length"),
        ("ATRLength", "ATR Length"),
        ("Minimum P1-P2Leg ATR", "Minimum P1-P2 Leg ATR"),
        ("MinimumP1-P2LegATR", "Minimum P1-P2 Leg ATR"),
        ("Minimum Point3 Hold ATR", "Minimum Point 3 Hold ATR"),
        ("MinimumPoint3HoldATR", "Minimum Point 3 Hold ATR"),
        ("Minimum P3Retracement", "Minimum P3 Retracement"),
        ("MinimumP3Retracement", "Minimum P3 Retracement"),
        ("MaximumP3Retracement", "Maximum P3 Retracement"),
        ("Maximum StructureAge", "Maximum Structure Age"),
        ("Maximum Structure Age", "Maximum Structure Age"),
        ("Pivot Left Bars 2", "Pivot Left Bars"),
        ("Maximum P3 Retracement 0.92", "Maximum P3 Retracement"),
    ],
)
def test_match_canonical_label_variants(raw, expected):
    assert video.match_canonical_label(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "Reversal Score",
        "Waiting",
        "BTCUSD",
        "0.65",
        "",
        "AG Pro 1-2-3 Reversal Map",
        "Neckline Break Buffer ATR",
    ],
)
def test_match_canonical_label_rejects_non_fields(raw):
    assert video.match_canonical_label(raw) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2", 2.0),
        ("14", 14.0),
        ("0.65", 0.65),
        (" 0.05 ", 0.05),
        ("0.92", 0.92),
        ("160", 160.0),
        ("0.20", 0.2),
        ("0.10", 0.1),
    ],
)
def test_parse_numeric_value_readable(raw, expected):
    assert video.parse_numeric_value(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "0.",
        "0.65s",
        "66%",
        "1,040.9",
        "0.1 0.2",
        "\u2014",
        "O",
        "0.7/",
        "nan",
        "inf",
        "1e3",
        "-1",
    ],
)
def test_parse_numeric_value_rejects_ambiguous_or_non_values(raw):
    assert video.parse_numeric_value(raw) is None


def test_extract_settings_observations_pairs_labels_with_same_row_values():
    predictions = [
        _pred(90, 340, 250, 362, "ATR Length"),
        _pred(280, 342, 300, 352, "14"),
        _pred(90, 300, 250, 322, "Pivot Left Bars"),
        _pred(280, 302, 290, 312, "2"),
        _pred(560, 300, 700, 320, "BTCUSD"),
    ]
    observations = video.extract_settings_observations(
        predictions, seconds=16.4, frame="frames/frame_0016.40.jpg"
    )
    assert observations == [
        {
            "label": "Pivot Left Bars",
            "seconds": 16.4,
            "value": 2.0,
            "raw_text": "Pivot Left Bars 2",
            "frame": "frames/frame_0016.40.jpg",
            "readable": True,
        },
        {
            "label": "ATR Length",
            "seconds": 16.4,
            "value": 14.0,
            "raw_text": "ATR Length 14",
            "frame": "frames/frame_0016.40.jpg",
            "readable": True,
        },
    ]


def test_extract_settings_observations_keeps_unreadable_values_visible():
    predictions = [
        _pred(102, 533, 240, 561, "MinimumP3Retracement"),
        _pred(275, 535, 303, 549, "0.1"),
        _pred(97, 493, 241, 521, "MinimumPoint3HoldATR"),
        _pred(271, 495, 297, 509, "0.7/"),
        _pred(108, 608, 238, 638, "Maximum Structure Age"),
    ]
    observations = {
        item["label"]: item
        for item in video.extract_settings_observations(
            predictions, seconds=21.75, frame="frames/frame_0021.75.jpg"
        )
    }
    assert observations["Minimum P3 Retracement"]["readable"] is True
    assert observations["Minimum P3 Retracement"]["value"] == 0.1

    hold = observations["Minimum Point 3 Hold ATR"]
    assert hold["value"] is None
    assert hold["readable"] is False
    assert hold["raw_text"] == "Minimum Point 3 Hold ATR 0.7/"

    age = observations["Maximum Structure Age"]
    assert age["value"] is None
    assert age["readable"] is False
    assert age["raw_text"] == "Maximum Structure Age"


def test_extract_settings_observations_does_not_steal_adjacent_row_value():
    predictions = [
        _pred(90, 300, 250, 322, "Pivot Right Bars"),
        _pred(90, 340, 250, 362, "ATR Length"),
        _pred(280, 342, 300, 352, "14"),
    ]
    observations = {
        item["label"]: item
        for item in video.extract_settings_observations(
            predictions, seconds=16.4, frame="frames/frame_0016.40.jpg"
        )
    }
    assert observations["Pivot Right Bars"]["value"] is None
    assert observations["Pivot Right Bars"]["readable"] is False
    assert observations["ATR Length"]["value"] == 14.0
    assert observations["ATR Length"]["readable"] is True


def test_extract_settings_observations_marks_multiple_values_ambiguous():
    predictions = [
        _pred(90, 300, 250, 322, "Maximum P3 Retracement"),
        _pred(280, 302, 310, 312, "0.9"),
        _pred(320, 302, 350, 312, "0.92"),
    ]
    observations = video.extract_settings_observations(
        predictions, seconds=22.6, frame="frames/frame_0022.60.jpg"
    )
    assert len(observations) == 1
    observation = observations[0]
    assert observation["label"] == "Maximum P3 Retracement"
    assert observation["value"] is None
    assert observation["readable"] is False
    assert "0.9" in observation["raw_text"]
    assert "0.92" in observation["raw_text"]


@pytest.mark.parametrize("scores", [(0.6, 0.99), (0.99, 0.6)])
def test_uncertain_label_or_number_needs_review(scores):
    predictions = [
        _pred(80, 310, 220, 328, "ATR Length", scores[0]),
        _pred(255, 300, 270, 318, "27", scores[1]),
    ]
    row, = video.extract_settings_observations(predictions, 3.0, "frames/test.png")
    assert row["value"] is None
    assert not row["readable"]
    assert row["raw_text"] == "ATR Length 27"


def test_extract_settings_observations_reads_inline_value():
    predictions = [
        _pred(90, 300, 380, 322, "Maximum P3 Retracement 0.92"),
        _pred(600, 300, 710, 322, "BTCUSD"),
    ]
    observations = video.extract_settings_observations(
        predictions, seconds=22.0, frame="frames/frame_0022.00.jpg"
    )
    assert observations == [
        {
            "label": "Maximum P3 Retracement",
            "seconds": 22.0,
            "value": 0.92,
            "raw_text": "Maximum P3 Retracement 0.92",
            "frame": "frames/frame_0022.00.jpg",
            "readable": True,
        }
    ]


def test_extract_settings_observations_returns_empty_without_settings_labels():
    predictions = [
        _pred(100, 200, 300, 220, "Reversal Score"),
        _pred(300, 200, 340, 220, "84/A"),
    ]
    assert (
        video.extract_settings_observations(
            predictions, seconds=25.0, frame="frames/frame_0025.00.jpg"
        )
        == []
    )


def test_extract_symbol_candidates_preserves_gold_and_bitcoin_conflict():
    texts = [
        "Gold indicator",
        "BTCUSD",
        "Bitcoin / U.S. Dollar",
        "Spot \u00b7 Crypto",
        "64,470",
    ]
    assert video.extract_symbol_candidates(texts) == ["BTCUSD", "GOLD"]


def test_extract_symbol_candidates_supports_ocr_concatenation():
    assert video.extract_symbol_candidates(
        ["Goldindicator", "BitcoinU.S.Dollar"]
    ) == ["BTCUSD", "GOLD"]


def test_extract_symbol_candidates_ignores_hashtags_and_noise():
    texts = [
        "#gold #BTCUSD #bitcoin",
        "64,470",
        "NIF\u00b723,767",
        "5.80.46%",
        "AGP123R",
    ]
    assert video.extract_symbol_candidates(texts) == []


def test_extract_symbol_candidates_returns_empty_for_no_text():
    assert video.extract_symbol_candidates([]) == []


def test_summarize_uncertainties_surfaces_missing_unreadable_and_conflict():
    observations = [
        {
            "label": "Pivot Left Bars",
            "seconds": 16.0,
            "value": 2.0,
            "raw_text": "Pivot Left Bars 2",
            "frame": "frames/a.jpg",
            "readable": True,
        },
        {
            "label": "ATR Length",
            "seconds": 16.0,
            "value": None,
            "raw_text": "ATR Length 0.7/",
            "frame": "frames/a.jpg",
            "readable": False,
        },
    ]
    notes = video.summarize_uncertainties(observations, ["BTCUSD", "GOLD"])
    joined = "\n".join(notes)
    assert "ATR Length" in joined
    assert "Minimum Point 3 Hold ATR" in joined
    assert "BTCUSD" in joined and "GOLD" in joined
    assert "Pivot Left Bars" not in joined


def test_summarize_uncertainties_notes_missing_symbol_evidence():
    notes = video.summarize_uncertainties([], [])
    assert any("symbol" in note.lower() for note in notes)


def test_summarize_uncertainties_clean_when_complete_and_unambiguous():
    observations = [
        {
            "label": label,
            "seconds": 1.0,
            "value": 1.0,
            "raw_text": f"{label} 1",
            "frame": "frames/a.jpg",
            "readable": True,
        }
        for label in video.CANONICAL_LABELS
    ]
    assert video.summarize_uncertainties(observations, ["BTCUSD"]) == []


def test_select_frame_timestamps_overview_and_dense_windows():
    frames = video.select_frame_timestamps(54.4)
    times = [frame["seconds"] for frame in frames]
    assert times == sorted(set(times))
    assert min(times) == 0.0
    assert max(times) <= 54.4
    assert any(frame["kind"] == "overview" for frame in frames)
    assert any(frame["kind"] == "settings_edit" for frame in frames)

    dense_initial = [t for t in times if 16.0 <= t <= 17.2]
    assert len(dense_initial) == 7
    assert max(b - a for a, b in zip(dense_initial, dense_initial[1:])) <= 0.2 + 1e-9

    dense_edits = [t for t in times if 19.6 <= t <= 24.2]
    assert len(dense_edits) == 24
    assert max(b - a for a, b in zip(dense_edits, dense_edits[1:])) <= 0.2 + 1e-9

    assert frames[times.index(24.0)]["kind"] == "settings_edit"
    assert 54.0 in times


def test_select_frame_timestamps_short_video():
    frames = video.select_frame_timestamps(1.0)
    times = [frame["seconds"] for frame in frames]
    assert times == sorted(set(times))
    assert all(0.0 <= t < 1.0 for t in times)
    assert 0.0 in times


def test_transient_typing_state_and_misread_cannot_replace_confirmed_values():
    frame_predictions = [
        (
            21.75,
            [
                _pred(97, 493, 241, 521, "MinimumPoint3HoldATR"),
                _pred(271, 495, 297, 509, "0.7/"),
                _pred(102, 533, 240, 561, "MinimumP3Retracement"),
                _pred(275, 535, 303, 549, "0.92"),
            ],
        ),
        (
            22.0,
            [
                _pred(100, 492, 244, 520, "MinimumPoint3HoldATR"),
                _pred(271, 492, 294, 507, "0.2"),
                _pred(105, 531, 242, 559, "MinimumP3Retracement"),
                _pred(272, 525, 309, 547, "0.1"),
            ],
        ),
        (
            22.4,
            [
                _pred(104, 530, 246, 560, "MaximumP3Retracement"),
                _pred(275, 531, 307, 549, "0.94"),
            ],
        ),
        (
            24.0,
            [
                _pred(101, 587, 242, 616, "Maximum P3 Retracement"),
                _pred(274, 598, 298, 612, "0.9"),
                _pred(99, 551, 236, 576, "Minimum P3 Retracement"),
                _pred(268, 548, 290, 564, "0.1"),
            ],
        ),
    ]
    observations = []
    for seconds, predictions in frame_predictions:
        observations.extend(
            video.extract_settings_observations(
                predictions,
                seconds=seconds,
                frame=f"frames/frame_{seconds:07.2f}.jpg",
            )
        )
    rows = [
        (item["label"], item["seconds"], item["value"])
        for item in observations
        if item["readable"]
    ]
    assert final_values(rows) == {
        "Minimum Point 3 Hold ATR": 0.2,
        "Minimum P3 Retracement": 0.1,
        "Maximum P3 Retracement": 0.9,
    }


def test_extract_video_evidence_rejects_missing_source_before_output_or_ocr(
    tmp_path, monkeypatch
):
    calls = []
    monkeypatch.setattr(
        video, "_create_ocr_engine", lambda: calls.append("ocr loaded")
    )
    source = tmp_path / "missing.mp4"
    output = tmp_path / "out"
    with pytest.raises(FileNotFoundError):
        video.extract_video_evidence(source, output)
    assert not output.exists()
    assert calls == []


def test_extract_video_evidence_rejects_repo_or_nonempty_output_before_ocr(
    tmp_path, monkeypatch
):
    calls = []
    monkeypatch.setattr(
        video, "_create_ocr_engine", lambda: calls.append("ocr loaded")
    )
    source = tmp_path / "sample.mp4"
    source.write_bytes(b"not valid media")
    repository = Path(video.__file__).resolve().parents[1]
    forbidden_output = repository / ".strategy_lab_video_output_should_not_exist"
    assert not forbidden_output.exists()
    with pytest.raises(ValueError, match="outside the repository"):
        video.extract_video_evidence(source, forbidden_output)
    assert not forbidden_output.exists()

    output = tmp_path / "out"
    output.mkdir()
    sentinel = output / "existing.txt"
    sentinel.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        video.extract_video_evidence(source, output)
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert calls == []


def test_output_size_bytes_sums_nested_files(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"1234")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.bin").write_bytes(b"123456")
    assert video.output_size_bytes(tmp_path) == 10


def test_peak_rss_bytes_is_positive():
    assert video.peak_rss_bytes() > 0


def test_production_module_does_not_import_probe_or_reference_files():
    source = Path(video.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    assert not any("strategy_lab_probe" in module for module in modules)
    assert "expected.json" not in source
    assert "run.json" not in source


def _make_synthetic_video(tmp_path):
    cv2 = pytest.importorskip("cv2")
    import numpy as np

    frame = np.full((1280, 720, 3), 255, dtype=np.uint8)
    lines = [
        ("AGP123R", 120, 220),
        ("Pivot Left Bars", 100, 320),
        ("2", 480, 320),
        ("Maximum P3 Retracement", 100, 520),
        ("0.92", 600, 520),
        ("Gold indicator", 160, 1080),
    ]
    for text, x, y in lines:
        cv2.putText(
            frame,
            text,
            (x, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.3,
            (0, 0, 0),
            3,
            cv2.LINE_AA,
        )
    still = tmp_path / "still.png"
    cv2.imwrite(str(still), frame)
    source = tmp_path / "synthetic.mp4"
    subprocess.run(
        [
            video.resolve_ffmpeg(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-loop",
            "1",
            "-i",
            str(still),
            "-t",
            "1.0",
            "-r",
            "10",
            "-pix_fmt",
            "yuv420p",
            "-y",
            str(source),
        ],
        check=True,
    )
    return source


def test_extract_video_evidence_end_to_end_with_synthetic_video(tmp_path):
    pytest.importorskip("cv2")
    source = _make_synthetic_video(tmp_path)
    output = tmp_path / "out"
    output.mkdir()
    if os.name == "posix":
        output.chmod(0o777)
    result = video.extract_video_evidence(source, output)

    assert set(result) == {
        "metadata",
        "frames",
        "ocr_observations",
        "symbol_candidates",
        "uncertainties",
        "tool_versions",
        "metrics",
    }
    assert result["metadata"]["width"] == 720
    assert result["metadata"]["height"] == 1280
    assert result["metadata"]["fps"] == pytest.approx(10.0)
    assert result["metadata"]["duration_seconds"] == pytest.approx(1.0, abs=0.15)
    assert result["frames"]
    for frame in result["frames"]:
        assert not Path(frame["path"]).is_absolute()
        assert (output / frame["path"]).is_file()
        assert frame["kind"] in {"overview", "settings_edit"}
    raw_ocr = json.loads((output / "ocr.json").read_text(encoding="utf-8"))
    assert raw_ocr["frames"]
    assert "predictions" in raw_ocr["frames"][0]
    assert "GOLD" in result["symbol_candidates"]
    observations = {item["label"]: item for item in result["ocr_observations"]}
    assert observations["Pivot Left Bars"]["value"] == 2.0
    assert observations["Pivot Left Bars"]["readable"] is True
    assert observations["Maximum P3 Retracement"]["value"] == 0.92
    assert observations["Maximum P3 Retracement"]["readable"] is True
    assert any("Minimum P1-P2 Leg ATR" in note for note in result["uncertainties"])
    assert result["metrics"]["output_bytes"] > 0
    assert result["metrics"]["peak_rss_bytes"] > 0
    assert result["metrics"]["elapsed_seconds"] > 0
    assert result["tool_versions"]
    if os.name == "posix":
        assert stat.S_IMODE(output.stat().st_mode) == 0o700
        assert stat.S_IMODE((output / "frames").stat().st_mode) == 0o700
        assert stat.S_IMODE((output / "ocr.json").stat().st_mode) == 0o600
        for frame in result["frames"]:
            assert stat.S_IMODE((output / frame["path"]).stat().st_mode) == 0o600
