# Changelog

## Unreleased

- Isolate Percival estimator instances per track and version its cache independently.
- Prefer TempoCNN for the primary BPM; retain both estimates when selected.
- Add `--refresh-models` for targeted recomputation of selected analyses.
- Prevent overlapping scans and watchers sharing a data directory using a Linux advisory lock.
- Improve SQLite initialization diagnostics.
- Normalize common model label aliases without changing raw predictions.
- Report discovery totals, scan progress, elapsed time, estimated remaining time and model timings (single-worker logging).
