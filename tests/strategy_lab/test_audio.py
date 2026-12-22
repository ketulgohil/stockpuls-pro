"""Offline tests for the Strategy Lab audio evidence helpers.

These tests never download or load a Whisper model and never read the private
sample reel. They exercise deterministic extraction and contract assembly with
synthetic, timestamped segments.
"""

from pathlib import Path

import pytest

from scripts.strategy_lab_audio import (
    _ensure_model,
    assess_uncertainties,
    build_evidence,
    decode_audio_16k_mono,
    extract_numbers,
    extract_trading_terms,
    package_versions,
    peak_rss_bytes,
    resolve_model_dir,
    resolve_model_name,
    transcribe_evidence,
)


def test_incomplete_local_snapshot_cannot_trigger_remote_tokenizer(tmp_path):
    for name in ("config.json", "model.bin", "vocabulary.txt"):
        (tmp_path / name).touch()
    with pytest.raises(FileNotFoundError, match="tokenizer.json"):
        _ensure_model(str(tmp_path), tmp_path)


def test_named_model_uses_offline_cache_even_without_offline_env(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)

    def lookup(name, *, local_files_only, cache_dir):
        assert name == "small"
        assert local_files_only is True
        assert cache_dir == str(tmp_path)
        raise FileNotFoundError("cache miss")

    monkeypatch.setitem(sys.modules, "faster_whisper.utils", SimpleNamespace(download_model=lookup))
    with pytest.raises(FileNotFoundError, match="cache miss"):
        _ensure_model("small", tmp_path)


def test_english_only_model_is_rejected_before_decode(tmp_path):
    source = tmp_path / "sample.mp4"
    source.touch()
    with pytest.raises(ValueError, match="multilingual"):
        transcribe_evidence(source, tmp_path / "out", "small.en")


def test_transcript_cannot_be_written_in_repo(tmp_path):
    source = tmp_path / "sample.mp4"
    source.touch()
    with pytest.raises(ValueError, match="outside the repository"):
        transcribe_evidence(source, Path(__file__).resolve().parent)


def test_nonempty_output_directory_is_rejected_without_changes(tmp_path):
    source = tmp_path / "sample.mp4"
    source.touch()
    output = tmp_path / "out"
    output.mkdir()
    sentinel = output / "existing.txt"
    sentinel.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError):
        transcribe_evidence(source, output)

    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_signed_and_fractional_values_preserve_magnitude_and_ranges():
    rows = extract_numbers([{"start": 0, "end": 2, "text": "-1.5% .25 ATR 10-20"}])
    assert [row["value"] for row in rows] == [-1.5, 0.25, 10, 20]


def test_untranscribed_tail_is_flagged_without_claiming_missed_speech():
    evidence = build_evidence(
        [{"start": 0, "end": 3, "text": "test"}], "hi", 0.95, {}, {},
        {"audio_seconds": 7.5},
    )
    assert any("3.00-7.50" in note for note in evidence["uncertainties"])


def test_missing_source_raises_before_creating_output(tmp_path):
    source = tmp_path / "missing.mp4"
    output = tmp_path / "out"

    with pytest.raises(FileNotFoundError):
        transcribe_evidence(source, output)

    assert not output.exists()


def test_trading_terms_are_timestamped_and_grounded_in_segment_text():
    segments = [
        {
            "start": 1.0,
            "end": 3.2,
            "text": "Nifty 50 me breakout ke baad retest dekho",
        },
        {
            "start": 3.2,
            "end": 6.0,
            "text": "kharido ya becho, stop loss 24,200 ke neeche",
        },
        {
            "start": 6.0,
            "end": 8.0,
            "text": "स्टॉप लॉस और टारगेट सेट करो",
        },
    ]

    terms = extract_trading_terms(segments)
    canonical = {term["canonical"] for term in terms}

    assert {"nifty", "breakout", "retest", "buy", "sell", "stop_loss", "target"} <= canonical
    for term in terms:
        assert {"term", "canonical", "start", "end", "text", "uncertain"} <= set(term)
        assert term["term"].casefold() in term["text"].casefold()

    stop_loss_terms = [term for term in terms if term["canonical"] == "stop_loss"]
    assert len(stop_loss_terms) == 2
    assert {term["term"] for term in stop_loss_terms} == {"stop loss", "स्टॉप लॉस"}
    # "loss" is only reported when it is not part of the longer "stop loss" term.
    assert "loss" not in canonical


def test_trading_terms_do_not_match_inside_unrelated_words():
    segments = [
        {
            "start": 0.0,
            "end": 1.0,
            "text": "longer shortcut called supportive market",
        }
    ]

    canonical = {term["canonical"] for term in extract_trading_terms(segments)}

    assert "long" not in canonical
    assert "short" not in canonical
    assert "call" not in canonical
    assert "support" not in canonical
    assert "market" in canonical


def test_hinglish_and_devanagari_trading_terms():
    segments = [
        {"start": 0.0, "end": 2.0, "text": "tezi aa rahi hai, mandi nahi"},
        {"start": 2.0, "end": 4.0, "text": "क्रिप्टो में तेजी और मंदी"},
    ]

    terms = extract_trading_terms(segments)
    canonical = {term["canonical"] for term in terms}

    assert {"bullish", "bearish", "crypto"} <= canonical
    assert any(term["term"] == "क्रिप्टो" for term in terms)
    assert any(term["term"] == "तेजी" for term in terms)


def test_number_normalization_for_currency_commas_percent_and_units():
    segments = [
        {"start": 0.0, "end": 2.0, "text": "₹1,00,000 ka target hai"},
        {"start": 2.0, "end": 4.0, "text": "Rs 24,500.50 par support, 15% risk"},
        {"start": 4.0, "end": 6.0, "text": "0.65 ATR aur 2 lakh volume, $100"},
    ]

    numbers = extract_numbers(segments)
    by_text = {number["text"]: number for number in numbers}

    assert by_text["₹1,00,000"]["value"] == 100000.0
    assert by_text["₹1,00,000"]["unit"] == "INR"
    assert by_text["₹1,00,000"]["uncertain"] is False
    assert by_text["Rs 24,500.50"]["value"] == 24500.5
    assert by_text["Rs 24,500.50"]["unit"] == "INR"
    assert by_text["15%"]["value"] == 15.0
    assert by_text["15%"]["unit"] == "percent"
    assert by_text["0.65 ATR"]["value"] == 0.65
    assert by_text["0.65 ATR"]["unit"] == "ATR"
    assert by_text["2 lakh"]["value"] == 200000.0
    assert by_text["2 lakh"]["unit"] is None
    assert by_text["$100"]["value"] == 100.0
    assert by_text["$100"]["unit"] == "USD"

    for number in numbers:
        assert {"text", "value", "start", "end", "context", "unit", "uncertain"} <= set(
            number
        )
        assert number["text"] in number["context"]


def test_index_names_are_not_treated_as_trading_numbers():
    segments = [
        {"start": 0.0, "end": 2.0, "text": "Nifty 50 aur Bank Nifty 50 me"},
        {"start": 2.0, "end": 4.0, "text": "S&P 500 compare"},
    ]

    numbers = extract_numbers(segments)

    assert [number["text"] for number in numbers] == []


def test_bare_and_irregular_numbers_are_flagged_uncertain():
    segments = [
        {"start": 0.0, "end": 2.0, "text": "target 24500 level"},
        {"start": 2.0, "end": 4.0, "text": "1,00,00 ka galat format"},
    ]

    numbers = extract_numbers(segments)
    by_text = {number["text"]: number for number in numbers}

    assert by_text["24500"]["value"] == 24500.0
    assert by_text["24500"]["unit"] is None
    assert by_text["24500"]["uncertain"] is True
    assert by_text["1,00,00"]["value"] == 10000.0
    assert by_text["1,00,00"]["uncertain"] is True


def test_devanagari_digits_and_hindi_units_are_normalized():
    segments = [
        {
            "start": 0.0,
            "end": 2.0,
            "text": "२४,५०० रुपये और १५ प्रतिशत",
        },
        {"start": 2.0, "end": 4.0, "text": "1.5 करोड़"},
    ]

    numbers = extract_numbers(segments)
    by_text = {number["text"]: number for number in numbers}

    assert by_text["२४,५०० रुपये"]["value"] == 24500.0
    assert by_text["२४,५०० रुपये"]["unit"] == "INR"
    assert by_text["१५ प्रतिशत"]["value"] == 15.0
    assert by_text["१५ प्रतिशत"]["unit"] == "percent"
    assert by_text["1.5 करोड़"]["value"] == 15000000.0


def test_hyphenated_indicator_name_is_not_split_into_numbers():
    segments = [{"start": 0.0, "end": 2.0, "text": "AG Pro 1-2-3 reversal map"}]

    assert extract_numbers(segments) == []


def test_uncertainties_flag_low_confidence_and_language_detection():
    segments = [
        {
            "start": 12.0,
            "end": 14.0,
            "text": "target 24500",
            "avg_logprob": -1.5,
            "no_speech_prob": 0.7,
        }
    ]
    terms = extract_trading_terms(segments)
    numbers = extract_numbers(segments)

    notes = assess_uncertainties(segments, "hi", 0.42, terms, numbers)
    joined = " ".join(notes).lower()

    assert any("human" in note.lower() for note in notes)
    assert "language" in joined
    assert "0.42" in joined
    assert "12.00" in joined
    assert any("confidence" in note.lower() for note in notes)
    assert all(term["uncertain"] for term in terms)
    assert all(number["uncertain"] for number in numbers)


def test_mixed_script_is_flagged():
    notes = assess_uncertainties(
        [{"start": 0.0, "end": 1.0, "text": "nifty में breakout"}],
        "hi",
        0.91,
        [],
        [],
    )

    assert any("script" in note.lower() for note in notes)


def test_empty_transcript_does_not_fabricate_terms_or_numbers():
    assert extract_trading_terms([]) == []
    assert extract_numbers([]) == []

    notes = assess_uncertainties([], "en", 1.0, [], [])
    assert any("no speech" in note.lower() for note in notes)


def test_build_evidence_contract_shape_with_synthetic_segments():
    segments = [
        {
            "start": 0.0,
            "end": 2.0,
            "text": "Nifty breakout, target 24,500",
            "avg_logprob": -0.2,
            "no_speech_prob": 0.05,
        }
    ]
    model = {
        "name": "small",
        "device": "cpu",
        "compute_type": "int8",
        "version": "test-revision",
    }
    metrics = {
        "elapsed_seconds": 1.0,
        "peak_rss_bytes": 100,
        "output_bytes": 200,
        "model_download_seconds": 0.0,
    }

    evidence = build_evidence(
        segments=segments,
        language="hi",
        language_probability=0.91,
        model=model,
        tool_versions={"python": "3.12"},
        metrics=metrics,
    )

    required = {
        "transcript_path",
        "segments",
        "language",
        "language_probability",
        "trading_terms",
        "numbers",
        "uncertainties",
        "model",
        "tool_versions",
        "metrics",
    }
    assert required <= set(evidence)
    assert evidence["transcript_path"] == "transcript.json"
    assert evidence["segments"] == [
        {"start": 0.0, "end": 2.0, "text": "Nifty breakout, target 24,500"}
    ]
    assert evidence["language"] == "hi"
    assert evidence["language_probability"] == 0.91
    assert evidence["model"] == model
    assert evidence["tool_versions"] == {"python": "3.12"}
    assert evidence["metrics"] == metrics
    assert evidence["human_reviewed"] is False
    assert evidence["human_corrections"] == []
    assert {term["canonical"] for term in evidence["trading_terms"]} >= {
        "nifty",
        "breakout",
        "target",
    }
    assert any(number["text"] == "24,500" for number in evidence["numbers"])


def test_model_name_and_directory_resolution(tmp_path):
    assert resolve_model_name(None, env={}) == "small"
    assert resolve_model_name(None, env={"STRATEGY_LAB_WHISPER_MODEL": "base"}) == "base"
    assert resolve_model_name("tiny", env={"STRATEGY_LAB_WHISPER_MODEL": "base"}) == "tiny"
    assert resolve_model_name("  ", env={"STRATEGY_LAB_WHISPER_MODEL": "base"}) == "base"

    home = tmp_path / "home"
    assert resolve_model_dir(env={"HOME": str(home)}) == (
        home / ".strategy-lab-phase0" / "models"
    ).resolve()

    custom = tmp_path / "custom-models"
    assert resolve_model_dir(env={"STRATEGY_LAB_MODEL_DIR": str(custom)}) == custom.resolve()


def test_model_directory_inside_repository_is_rejected():
    repository = Path(__file__).resolve().parents[2]

    with pytest.raises(ValueError):
        resolve_model_dir(env={"STRATEGY_LAB_MODEL_DIR": str(repository / "models")})


def test_tool_versions_and_peak_rss_are_available_without_loading_a_model():
    versions = package_versions()

    assert versions["python"]
    assert "faster-whisper" in versions
    assert peak_rss_bytes() > 0


def test_decode_audio_resamples_synthetic_wav_to_16k_float32_mono(tmp_path):
    import math
    import struct
    import wave

    pytest.importorskip("av")
    np = pytest.importorskip("numpy")

    wav_path = tmp_path / "tone.wav"
    sample_rate = 8000
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        frames = []
        for index in range(int(sample_rate * 0.25)):
            sample = int(10000 * math.sin(2 * math.pi * 440 * index / sample_rate))
            frames.append(struct.pack("<hh", sample, sample))
        handle.writeframes(b"".join(frames))

    audio = decode_audio_16k_mono(wav_path)

    assert audio.dtype == np.float32
    assert audio.ndim == 1
    assert abs(len(audio) / 16000 - 0.25) < 0.05
    assert float(np.max(np.abs(audio))) > 0.01


def test_offline_transcription_writes_private_evidence(tmp_path, monkeypatch):
    import json
    import sys
    from types import SimpleNamespace

    from scripts import strategy_lab_audio as audio

    snapshot = tmp_path / "models--test--small" / "snapshots" / "revision"
    snapshot.mkdir(parents=True)
    for filename in ("model.bin", "config.json", "tokenizer.json"):
        (snapshot / filename).touch()
    source = tmp_path / "sample.mp4"
    source.touch()
    output = tmp_path / "run"
    output.mkdir()
    output.chmod(0o777)

    class LocalModel:
        supported_languages = ["hi", "en"]

        def __init__(self, path, **options):
            assert Path(path) == snapshot.resolve()
            assert options["local_files_only"] is True
            assert options["device"] == "cpu" and options["compute_type"] == "int8"

        def transcribe(self, waveform, **options):
            assert options["language"] is None
            segment = SimpleNamespace(
                start=0, end=1, text="target 12", temperature=0,
                avg_logprob=-0.1, no_speech_prob=0.05,
            )
            return iter([segment]), SimpleNamespace(
                language="en", language_probability=0.98, duration=1, duration_after_vad=1,
            )

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(
        WhisperModel=LocalModel, __version__="test",
    ))
    monkeypatch.setattr(audio, "decode_audio_16k_mono", lambda source: range(16000))
    result = transcribe_evidence(source, output, str(snapshot))
    transcript = output / result["transcript_path"]
    saved = json.loads(transcript.read_text())
    assert saved["model"]["version"] == "revision"
    assert saved["segments"][0]["text"] == "target 12"
    assert saved["metrics"] == result["metrics"]
    assert saved["metrics"]["output_bytes"] == transcript.stat().st_size
    assert saved["metrics"]["model_download_seconds"] == 0
    assert output.stat().st_mode & 0o777 == 0o700
    assert transcript.stat().st_mode & 0o077 == 0
