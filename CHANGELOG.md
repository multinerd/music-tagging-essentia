# Changelog

## Unreleased

- Isolate Percival estimator instances per track and version its cache independently.
- Prefer TempoCNN for the primary BPM; retain both estimates when selected.
- Add `--refresh-models` for targeted recomputation of selected analyses.
- Prevent overlapping scans and watchers sharing a data directory using a Linux advisory lock.
- Improve SQLite initialization diagnostics.
- Normalize common model label aliases without changing raw predictions.
- Report discovery totals, scan progress, elapsed time, estimated remaining time and model timings (single-worker logging).

- Add independent centered MAEST sampling and setup/inference timing.
- Preserve both BPM fields and export agreement diagnostics.
- Estimate remaining work from full-track inference rather than cached completions.
- Extend vocabulary aliases.
