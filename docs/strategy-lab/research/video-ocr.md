# Phase 0: local video and OCR

2026-12-20 · Controlled offline measurement on macOS 26.7.3 (25G342),
x86_64 Intel Core i9-9980HK at 2.40 GHz, 32 GiB physical RAM. The private
13,493,539-byte input matched the SHA-256 in the lane matrix. This check
covers the video lane only. Linux parity requires a separate measurement.

## Reproduction

Use a fresh private output directory outside the checkout. From the repository
root with the coordinator's environment:

```sh
TESTING=1 venv/bin/python -B -m pytest -p no:cacheprovider --confcutdir=tests/strategy_lab -q tests/strategy_lab/test_video.py
venv/bin/python -B - <<'PY'
from pathlib import Path
import json
from scripts.strategy_lab_video import extract_video_evidence

lab = Path.home() / ".strategy-lab-phase0"
out = lab / "agent2-video" / "repeat"
result = extract_video_evidence(lab / "sample.mp4", out)
(out / "video.json").write_text(json.dumps(result))
PY
```

Python 3.12.14, imageio-ffmpeg 0.8.2, FFmpeg 9.0.2-tessus,
rapidocr-onnxruntime 1.4.4, ONNX Runtime 1.23.2, NumPy 2.5.5.
Both OpenCV Python distributions (regular and headless) were present at
5.1.0.95. RapidOCR used its bundled `ch_PP-OCRv4_det_infer.onnx` and
`ch_PP-OCRv4_rec_infer.onnx` on CPU, four intra-op threads and one inter-op
thread, with orientation classification off. Both active sessions reported
`CPUExecutionProvider` only. No new install in this lane.

The focused suite passed 75 tests, including a generated MP4 decoded and
recognized locally and private-output rejection/permission checks. The initial
test run failed at import before implementation.
The first implementation confused an MP4 codec tag with the video dimensions.
Tests also exposed overlapping text and vertically displaced values in the
synthetic fixtures; those fixtures now render distinct rows and columns.

## Evidence review

**Corrected macOS run: 8/8 last readings matched without corrections.**
The 720 × 1280, 30 fps, 54.4 s video produced 55 frames and 240 setting
observations: 232 readable, eight flagged. All eight last readings were
present at 24.0 s. Elapsed time was 241.32 s with another extraction running
concurrently for part of the measurement. Peak Python process RSS was
1,506,684,928 bytes (excludes FFmpeg child processes); PNGs and `ocr.json`
totalled 33,289,596 bytes. The separate result summary is excluded.

The first run was rejected for incorrect video dimensions despite matching
all eight last readings. The parser now rejects zero-width codec tags.
The comparison uses `final_values` on readable observations and `differences`
against the private last-visible reference **after** extraction. Neither
the parser nor the OCR engine receives the numeric reference.

| Setting | OCR at 16.2 s | OCR at 24.0 s | Last visible reference |
|---|---:|---:|---:|
| Pivot Left Bars | 2 | 2 | 2 |
| Pivot Right Bars | 2 | 2 | 2 |
| ATR Length | 14 | 14 | 14 |
| Minimum P1-P2 Leg ATR | 0.65 | 0.65 | 0.65 |
| Minimum Point 3 Hold ATR | 0.05 | 0.2 | 0.20 |
| Minimum P3 Retracement | 0.15 | 0.1 | 0.10 |
| Maximum P3 Retracement | 0.92 | 0.9 | 0.90 |
| Maximum Structure Age | 160 | 160 | 160 |

Review is still required. Intermediate predictions include minimum retracement
0.11 at 21.8 s and maximum retracement 0.921 at 22.4 s. The maximum was
unreadable at 22.2, 22.6 and 22.8 s. Later readable frames supersede those
observations. At 14 s both `BTCUSD` and the gold overlay were recognized;
keep the instrument unresolved.

## Method and limitations

- Direct video extraction rejects outputs inside the repository or non-empty
  directories and writes owner-only permissions (`700` directories, `600`
  evidence files). The combined probe shares one private run directory, so its
  coordinator passes the already-created private output through explicitly.
- Full-frame overview every two seconds; the windows 16–17.2 and 19.6–24.2 s
  take precedence at 0.2 s intervals. Times are seek targets on this 30 fps
  clip. A brief intermediate edit can fall between samples.
- Each PNG retains the whole frame. For dense samples of this portrait layout,
  OCR uses the left panel (x 0–400, y 275–700) enlarged threefold with cubic
  interpolation. Raw engine text, scores, boxes mapped back to source pixels,
  frame links and per-frame symbol hits stay in private `ocr.json`.
- Label matching tolerates missing spaces. Row pairing allows for the tilted
  screen. Missing, multiple, malformed or low-confidence readings remain
  unreadable. The 0.8 score cutoff is heuristic; confident mistakes and
  partially typed numbers can survive. Inspect the original frames.
- Only gold and Bitcoin/USD text patterns are tested. Hashtags alone do not
  establish the market. Cropping, camera movement and unfamiliar layouts can
  hide relevant text. This experiment cannot establish the saved configuration,
  chart venue, strategy formula or trade performance.
