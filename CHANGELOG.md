# Changelog

The first release of this fork removes the upstream sponsor link. The original upstream history is preserved.

## 1.0.11

- Move the CLI, trainer, shared environment entry point, package and dependencies to `src/`. Move the service unit to `systemd/` and container files to `docker/`. Keep local configuration and runtime paths relative to the checkout root.
- Use the existing Python commands for downloads and monitoring in place of the shell wrappers.
- Cover all Discogs styles in `config/genre_map.example.json`, enable all labels in the example and list the separate Jamendo vocabulary for reference.
- Retain the MIT license and identify all external models, their sources and upstream licensing notices.

## 1.0.10

- Combine the original README and nine-step Picard setup with the current CLI, Compose, model selection, metadata safety, database and export instructions.
- Restore source comments where the corresponding behavior remains. Keep release notes here.

## 1.0.9

- Add optional centered MAEST sampling within the analysis window and separate setup and inference timings.
- Keep both estimator-specific BPM values alongside the selected primary BPM. Export tempo agreement diagnostics in JSON and TXT.
- Estimate remaining time from full analyses, distinguish partial work and cached results, and expand display aliases.

## 1.0.8

- Create a fresh Percival estimator per track and give that estimator its own cache revision.
- Prefer TempoCNN for primary BPM when available. Add targeted refresh with `--refresh-models`.
- Prevent overlapping scans and watchers in one data directory with a Linux advisory lock. Improve SQLite startup errors.
- Normalize common display labels while retaining the original predictions. Log discovery totals, progress, elapsed time, estimated remaining time and model timings.

## 1.0.7

- Provide an optional read-only evaluation preset for the full catalog, split genres, both BPM estimators and unlimited duration.
- Keep the local `.env` separate from the tracked templates.

## 1.0.6

- Integrate the selected [fork features](INTEGRATION.md) in a shared analysis engine. Add the model manifest, verified external downloads, classifiers, key and tempo analyses and multi-label custom training.
- Cache full results and embeddings by audio identity and model revision in SQLite. Add similarity search, JSON, TXT and NPY exports, file lists, polling, local events and parallel directory discovery.
- Default to database-only results. Add split genres, native multi-value tags, one field policy across supported formats, separate confidence fields and verified writes that preserve comments.
- Add CPU and GPU image management, external model and data mounts and FFmpeg decoding fallback.

## 1.0.5

- Remove `.github/FUNDING.yml` and its Buy Me a Coffee configuration.

## Upstream starting point

- Baseline at [priyeshj12/Essentia-to-Metadata, a30d354](https://github.com/priyeshj12/Essentia-to-Metadata/commit/a30d35440a0645d69aac0f46c48590b52a6cba5e), including the original upstream history.
- Includes the interactive library browser, automated tagging, parallel processing, analysis duration limits, format-specific metadata, Picard automation, MAEST, custom genre training and optional genre mapping.
