# Inbox Prototype

Historical mock only. The Phase 1 inbox stores references and permitted video evidence. Extraction, remote downloads, shared `.jobs` directories and automatic archiving in this sketch are outside the current implementation.

Mock of the inbox page showing job list, per-job details, evidence summary, and failure reason if FAILED.

## Job List

| ID | Status | Source SHA-256 | Channel | Elapsed | Evidence Summary |
|----|--------|----------------|---------|---------|------------------|
| `job-001` | extracted | `a1b2c3d4e5f6...` | file | ~12.3s | `Pivot Left Bars` `(symbol conflict)` |
| `job-002` | failed | `f6e5d4c3b2a1...` | url | ~0.5s | — `Network error` |

## Per-Job Details

### Job `job-001`

- **Status:** extracted
- **Source SHA-256:** `a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2`
- **Channel:** file
- **Imported from:** local video upload `/path/to/video.mp4`
- **Elapsed time:** ~12.3 seconds
- **Evidence summary:** `Pivot Left Bars (symbol conflict)`
  - First 3 OCR labels: `Pivot Left Bars`
  - Symbol conflict: YES (Pivot Left Bars vs Pivot Right Bars)
- **Evidence snippets:**
  - **OCR labels:** `Pivot Left Bars`, `symbol conflict detected`
  - **Transcript:** (partial) `Detected: Pivot Left Bars at timestamp 4.5s`
  - **Metrics:** `peak_rss_bytes: 256000000`, `output_bytes: 1048576`

### Job `job-002` (FAILED)

- **Status:** failed
- **Source SHA-256:** `f6e5d4c3b2a1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7`
- **Channel:** url
- **Imported from:** Instagram reel URL `https://instagram.com/reel/DbN2nBrKd9H`
- **Elapsed time:** ~0.5 seconds
- **Failure reason:** Network error — unable to reach Instagram URL
- **Evidence summary:** —
  - No OCR evidence available since import failed before extraction

## Failure States

| Status | Evidence Summary | Reason |
|--------|------------------|--------|
| `FAILED` | `—` or network error text | URL unreachable, Instagram blocked, unsupported format, file too large, inside Git |
| `EXTRACTED` | First 3 OCR labels + symbol conflict | Successful extraction from video |
| `PENDING` | — | Job queued, extraction in progress |
| `EXTRACTING` | — | Currently being processed |

## UI Notes

- The inbox lists all jobs under `$LAB/.jobs/` sorted by job ID (newest first).
- Clicking a job ID shows the full details panel with evidence snippets.
- FAILED jobs display a red warning banner with the failure reason.
- Jobs older than 30 days are automatically suppressed or marked `(archived)`.
- Evidence summary uses a chip-style display: `label1 + label2 label3 (conflict)`.
