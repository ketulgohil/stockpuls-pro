# Phase 0 audio transcription — macOS, 2026-12-20

**Review required.** Local transcription produced timestamped evidence. It did
not establish the instrument, prices, quantities, indicator settings or trading
rules. No human listening pass or verified reference transcript was available.
Missed speech, incorrect numbers, accuracy and Linux parity remain unmeasured.

## Reproduce privately

Use a private directory outside the checkout. The existing virtual environment
and cached weights were reused. These are setup commands for reproducing the
environment, not an installation log. No packages or weights were installed
during the offline verification.

```sh
export LAB="$HOME/.strategy-lab-phase0"
export STRATEGY_LAB_MODEL_DIR="$LAB/models"
umask 077
mkdir -p "$STRATEGY_LAB_MODEL_DIR"
# Setup only, if missing, in a separate Python 3.12 environment:
venv/bin/python -m pip install faster-whisper==1.2.1 ctranslate2==4.9.4 \
  av==19.1.0 numpy==2.5.5 onnxruntime==1.23.2 tokenizers==0.23.3 huggingface-hub==2.8.0
# One-time online staging only if the public weights are absent:
venv/bin/python - <<'PY'
import os
from faster_whisper.utils import download_model
print(download_model("small", cache_dir=os.environ["STRATEGY_LAB_MODEL_DIR"],
                     revision="536b0662742c02347bc0e980a01041f333bce120"))
PY
```

For a revision staged by hash, pass the printed snapshot directory as `--model`.
For a cache with `refs/main` pointing at that revision, use `small` as below.
The explicit argument takes precedence over `STRATEGY_LAB_WHISPER_MODEL`,
which defaults to `small`. Extraction uses local files only. Keep the snapshot,
its linked blobs and tokenizer together when moving the cache between hosts.

```sh
export TESTING=1 HF_HUB_OFFLINE=1
venv/bin/python -B -m scripts.strategy_lab_audio "$LAB/sample.mp4" \
  "$LAB/agent3-audio/offline" --model small
venv/bin/python -B -m pytest -p no:cacheprovider --noconftest -q tests/strategy_lab/test_audio.py
```

The focused suite passed 25 tests with the installed dependencies. It uses
synthetic inputs, including a stereo WAV, a stand-in for expensive inference,
and non-empty/in-repo output rejection with owner-only permissions. Direct
`transcribe_evidence` calls require an empty private directory; the combined
probe explicitly shares its already-created directory. The private
`transcript.json` retains predictions and confidence fields separately from any
human corrections. Keep it and the media outside Git; remove them after review
or when permission expires.

## Measured setup

- Intel Core i9-9980HK @ 2.40 GHz, 16 logical CPUs, 32 GiB RAM; 14,708,015,104
  bytes available at the start of the repeat run. macOS 26.7.3 x86_64, Python
  3.12.14. Runtime versions match the pins above; psutil 7.2.2 for available RAM.
- Multilingual `Systran/faster-whisper-small`, revision as above. Snapshot files
  total 486,212,372 bytes; `model.bin` is 483,546,902 bytes, SHA-256
  `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`.
- Sample SHA-256 `7610ad2405b28e112587a641a725aae33ef3aef7fd1f673b9646c128892111b6`,
  13,493,539 bytes. PyAV decoded 54.287 s of mono audio at 16 kHz. The script
  supplies a float32 waveform to Whisper to avoid a file-decoder compatibility
  issue. CPU int8, one worker, beam size 5, automatic language detection,
  previous-text conditioning, no VAD or word timestamps.

| Cached run | Decode | Load | Transcribe | Elapsed | Peak process RSS | Transcript bytes | Segments | Term matches | Numeric candidates |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Initial | 0.596 s | 3.580 s | 271.381 s | 277.605 s | 2,845,450,240 | 7,866 | 10 | 3 (2 uncertain) | 0 |
| Offline repeat | 0.442 s | 1.658 s | 470.367 s | 474.766 s | 2,839,437,312 | 7,484 | 7 | 3 (1 uncertain) | 3 (all uncertain) |
| Combined macOS probe | 0.450 s | 2.071 s | 376.188 s | 386.296 s | 3,199,086,592 | 7,451 | 12 | 2 (1 uncertain) | 0 |

Elapsed includes setup and model hashing through inference and metadata
collection, excluding final evidence assembly and writing. Model download time
was 0 s; cold setup time and bandwidth costs are unknown. No paid service was
used. The offline repeat and combined probe used `HF_HUB_OFFLINE=1` for the
cached revision. The combined probe command also ran the video lane and is
recorded in the [implementation tracker](../IMPLEMENTATION_TRACKER.md); its
audio elapsed is the audio portion of the total 534.14 s probe wall time.

## Findings

All three runs detected Hindi (`hi`, language probability 0.9907), which
describes language selection only. The reaches of the literal matcher differed:
the initial run tagged reversal at 6.16–9.40 s, level at 38.44–43.44 s and low
at 43.44–48.44 s (the latter two uncertain common words). The offline repeat
tagged reversal in three spans and found three uncertain numeric candidates in
17.40–26.26 s. The combined probe tagged reversal at 6.16–9.40 s and an
uncertain `trend` at 53.00–53.74 s, with no numeric candidates. Times refer to
whole segments, not exact word boundaries. Spelled-out numbers, phonetic
variants, code-switching and ASR variability can change these results; no
accuracy percentage or verified numeric value is claimed.

Repeated runs differed in segment count, elapsed time and extracted candidates,
so raw ASR output is not stable enough to approve automatically. Several
segments used temperature fallback and most late narration had low confidence;
the final ~54 s portion was unassigned differently across runs. Listen through
the edit windows and the end of the clip, verify every term and quantity, and
keep the market unresolved. Raw predictions remain private and unapproved;
human listening is still required.
