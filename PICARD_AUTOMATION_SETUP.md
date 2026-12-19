# Essentia Music Tagger - Picard Automation Setup Guide

Set up Essentia to analyze music automatically when MusicBrainz Picard saves files to your library. Start with external results, then choose any fields you want written.

## Overview

1. **Picard** saves or moves files to a music directory. A Docker path such as `/storage/Media/Audio/Music/Sources/Clean` may correspond to a different host path.
2. **The watcher** checks the destination using polling or local filesystem events. It waits for changed files to settle.
3. **Essentia** checks each requested model, saves results to SQLite and optionally fills selected metadata fields.

Use either the [Compose watcher](README.md#cpu-mode) or the native service below. Run one watcher per data directory. Point it at the final destination, outside any staging or download area.

## Prerequisites

- A Linux server with systemd, such as OpenMediaVault 7 on x86-64.
- MusicBrainz Picard configured to save to a known folder. For a Docker deployment, identify the host side of its music mount.
- SSH and administrator access to install the native service.
- Local storage for SQLite, model files and logs. A NAS or CIFS mount can hold the music.

## Step-by-Step Setup

Run the installation commands as root from the repository root on your server. Run the optional Docker commands from the checkout root as a user with Docker access. The example uses a dedicated `essentia` account. Adjust these paths to match the server.

### Step 1 — Install System Dependencies

```bash
apt update
apt install -y python3 python3-pip python3-venv ffmpeg mkvtoolnix inotify-tools libgomp1
```

Use a Python version with compatible wheels for the pinned packages. The CPU container uses Python 3.12.

### Step 2 — Create the Tagger Directory

Create the account once if it does not already exist. Give it read access to the music tree and traversal access to the parent directories.

```bash
id essentia || useradd --system --user-group --home-dir /var/lib/essentia-tagger --shell /usr/sbin/nologin essentia
install -d /opt/essentia-tagger
install -d -o essentia -g essentia /var/lib/essentia-tagger /var/lib/essentia-tagger/models
```

### Step 3 — Copy the Scripts

Use the same checkout for the scripts, model manifest and service. Copy the Python package as a directory so the manifest stays next to the model loader.

```bash
cp -R src /opt/essentia-tagger/
install -m 0644 systemd/essentia-tagger.service /etc/systemd/system/
```

The service starts `src/entrypoint.py watch` with the virtual environment directly. If you use another interpreter path, update `ExecStart` in a service override. Both the service and Docker use the same Python entry point.

### Step 4 — Create Python Virtual Environment

```bash
cd /opt/essentia-tagger
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r src/requirements.txt
.venv/bin/python src/tag_music.py --help
```

### Step 5 — Download Essentia Models

Run the downloader under the service account. Change `default` to `all` for the full collection, or use selected model IDs from [MODELS.md](MODELS.md).

```bash
runuser -u essentia -- .venv/bin/python src/tag_music.py --model-dir /var/lib/essentia-tagger/models --download default
runuser -u essentia -- .venv/bin/python src/tag_music.py --model-dir /var/lib/essentia-tagger/models --list-models
```

The downloader verifies both files in each pair. Keep the same model directory in the service configuration.

### Step 6 — Configure the Service

Create or edit `/etc/default/essentia-tagger`. Substitute the actual host folder for `/music`. This example selects the three default models and leaves the library untouched.

```ini
WATCH_DIR=/music
WATCH_MODE=poll
POLL_INTERVAL=300
SETTLE_SECONDS=20
SCAN_JOBS=4
WORKERS=1
DATA_DIR=/var/lib/essentia-tagger
MODEL_DIR=/var/lib/essentia-tagger/models
MODELS=default
GENRES=3
MOODS=5
GENRE_FORMAT=parent_child
GENRE_THRESHOLD=15
MOOD_THRESHOLD=0.5
MAX_DURATION=300
MAEST_DURATION=0
WRITE_MODE=none
```

For a local Linux directory you can choose `WATCH_MODE=inotify`. If a mount must be available before startup, add an appropriate `RequiresMountsFor=` entry in the unit's `[Unit]` section. Use a systemd drop-in for site-specific settings.

### Step 7 — Check the Setup

With the service stopped, replace the file path below with a real song. A preview can initialize the database and log, while leaving predictions and media unchanged.

```bash
runuser -u essentia -- .venv/bin/python src/tag_music.py "/music/Artist/Album/Song.flac" --auto --single-file --model-dir /var/lib/essentia-tagger/models --data-dir /var/lib/essentia-tagger --write missing --fields MOOD --dry-run
```

Verify the proposed fields and check the failure count. Omit the write and preview options for a database-only scan with the default native environment. A direct CLI command does not load the systemd environment file.

### Step 8 — Enable and Start the Service

```bash
systemctl daemon-reload
systemctl enable essentia-tagger
systemctl start essentia-tagger
systemctl status essentia-tagger
```

### Step 9 — Verify It's Working

```bash
journalctl -u essentia-tagger -f
```

Save a track in Picard. Look for the host path in the log after the polling and settling intervals. Existing files are included at startup. `waiting` means a change has yet to settle. `cached` indicates that the saved model results were available. With `WRITE_MODE=none`, `wrote=nothing` is expected.

## Configuration Reference

### Genre Format Styles

| Style | Example Output |
|-------|----------------|
| `parent_child` | "Rock - Alternative Rock" |
| `child_parent` | "Alternative Rock - Rock" |
| `child_only` | "Alternative Rock" |
| `raw` | "Rock---Alternative Rock" |
| `split` | Two values, `Rock` and `Alternative Rock` |

### Threshold Guidelines

| Selection | Inclusive | Starting point | Selective |
| --- | --- | --- | --- |
| Genre | 5–10% | 15% | 25–35% |
| Mood/theme | 0.1–0.5% | 0.5–1% | 3% or more |

### Command Line Arguments for src/tag_music.py

Use `python src/tag_music.py --help` in the activated environment or see the [CLI reference](README.md#cli-arguments-reference). The watcher takes `MODELS` and `WRITE_FIELDS` as space-separated lists. For example, `MODELS="default key percival"` selects the default predictions, musical key and Percival BPM.

## Who owns each tag?

Use `WRITE_MODE=none` with `MUSIC_ACCESS=ro` for a Lidarr-managed library that only needs analysis, recommendations or exports. In this mode there is no file update for Lidarr to react to. SQLite tracks model completion even if all standard tags were already present when the application first saw the song.

| Write mode | Behavior |
| --- | --- |
| `none` | Save analysis externally. Keep the media read-only. |
| `missing` | Fill each absent native or model-specific field once. Keep populated fields intact. |
| `custom` | Use the same fill-once rule in a separate namespace, for example `ESSENTIA_PREDICTED_GENRE`. These custom fields may require client-specific mapping. |

For a native mood trial with Compose, run the commands from the checkout root with copies in a disposable folder. Check the proposed values with the library still mounted read-only.

```bash
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger scan --write missing --fields MOOD --dry-run
```

To actually write the trial, point `MUSIC_DIR` at those copies and set `MUSIC_ACCESS=rw`. For a one-shot edit keep the background watcher stopped and run

```bash
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger scan --write missing --fields MOOD
```

For ongoing selective edits, set `WRITE_MODE=missing` and `WRITE_FIELDS=MOOD` in `.env`. Add `INITIALKEY BPM` to the allowlist only if you want those fields and have selected their analyses, for example `MODELS=default key percival`. Leave genre out if Lidarr owns it. Use one writing service per library. Rescan a small album in Navidrome and inspect the genre and mood filters before expanding any trial.

## What happens after another app edits a file?

1. A file change triggers a check of the encoded audio packets in its first audio stream. If only tags changed and packets match, saved results are reused.
2. The database independently tracks which fields were already written or preserved for each path and audio ID. Removing a previously handled mood does not cause the watcher to reinsert it. Selecting a new model can still produce new fields.
3. A rename, path-mapping change or new audio ID starts a new field history. Existing values remain protected in both fill modes. Keep the database and your paths stable. Deleting the database loses the history.

For a deliberate one-shot change, `--reapply` rechecks previously handled fields and fills only absent ones. `--overwrite` replaces selected fields for which a prediction is available. Use an explicit `--write` mode and narrow `--fields` before overwriting. A lower score than the threshold never triggers a field deletion. `--force` reruns inference independently of the write policy. None of these three options are available in watch mode.

## Fields and confidence

| Format | Genre | Mood | Key | BPM |
| --- | --- | --- | --- | --- |
| MP3 and ID3-backed files | `TCON` | `TMOO` | `TKEY` | `TBPM` |
| FLAC, Ogg Vorbis, Opus | `GENRE` | `MOOD` | `INITIALKEY` | `BPM` |
| M4A, MP4, M4V | `©gen` | iTunes freeform `MOOD` | iTunes freeform `initialkey` | `tmpo` |
| MKV | Global `GENRE` | Global `MOOD` | Global `INITIALKEY` | Global `BPM` |
| WMA | `WM/Genre` | `WM/Mood` | `WM/InitialKey` | `WM/BeatsPerMinute` |
| APEv2 | `GENRE` | `MOOD` | `INITIALKEY` | `BPM` |

MP3 writes can upgrade ID3v2.3 to v2.4. An existing ID3v1 trailer is preserved, and an older user-defined mood frame counts as a populated mood. Each frame can carry multiple text values. FLAC uses repeated fields. Native lists avoid delimiter guessing, including when a genre contains punctuation. See [Navidrome's tagging guidance](https://www.navidrome.org/docs/usage/library/tagging/). Client display of mood and custom fields varies. This application has no dependency on a running Navidrome instance.

Confidence stays in SQLite by default. `--confidence-tags` adds a separate JSON field, for example `ESSENTIA_MOOD_CONFIDENCE`, containing the value, source, original label and score for each selected prediction. The custom write mode uses `ESSENTIA_PREDICTED_MOOD_CONFIDENCE`. A retained field receives no new scores. Orphaned confidence blocks an automatic fill. An explicit overwrite refreshes the paired scores or removes that confidence field if disabled. If another program later changes the label, compare the scored value against the current label before using it. This application never uses comments for predictions and does not clean up comments left by older releases.

## Write safety and storage

The writer edits a temporary copy in the same directory, reads back changed fields, checks comments and the first audio stream's packet hash, and checks that the original has not changed before replacing it. The directory must be writable with enough free space for a full extra copy, including video. The process must be able to preserve owner and group. No persistent JSON, TXT or NPY files are placed beside tracks. Interrupted processes may leave a hidden `.essentia-*.tmp` file. Review it only after stopping the writer.

Symbolic links are skipped during discovery. Hardlinked tracks can be analyzed. Any edit requiring their replacement fails explicitly to avoid breaking links to downloads. Copy-and-replace may affect filesystem-specific ACLs and extended attributes. Keep backups and avoid concurrent writers. Unsupported tag containers such as bare AAC may be analyzable even when writing fails. MKV edits use `mkvextract` and `mkvpropedit` for global tags. Scoped tags stay in the original container copy. WAV keeps the existing ID3 approach.

## Polling and local events

```bash
python src/tag_music.py /music --auto --watch poll --poll-interval 300 --settle 20 --scan-jobs 4 --workers 1
```

- **NAS and CIFS** use polling. Every pass walks the selected trees, with directory listings distributed across `--scan-jobs` threads. Unchanged files with the same completed analysis and output settings skip hashing and inference. Mount only the desired root.
- **Local Linux filesystems** can use `--watch inotify` with `inotifywait`. A timeout reconciles missed events.
- **Startup and retries** include existing files. New and changed paths must keep the same size, timestamps and inode across the settling interval. A long paused transfer can still appear stable. Prefer atomic import moves or increase the interval. Failed files are logged and retried on subsequent passes.
- **Workers** use the same engine for single and multiprocess operation. One parent writes SQLite and tags. `--workers 0` selects up to four workers, or two for MAEST. Each loads separate model instances. Start with one worker for GPU or constrained memory.
- **Logs** are kept at `DATA_DIR/logs/tagger.log` with four rotated copies. `--quiet` suppresses informational console output. `--dry-run` can create logs and initialize the database schema but saves no predictions, exports or tag changes.

## Troubleshooting

### Tagger Keeps Re-Processing Files in a Loop

Check the path, selected analyses and data directory. A watcher revisits changed files and retries failures. A completed file with an unchanged signature and the same settings should be skipped. Keep a stable mount path and retain `analysis.sqlite3`. Review the `failures` and `handled` tables using [DATA.md](DATA.md). Avoid competing writers.

### Script Shows "Unknown option" Errors

Check the installed CLI and the unit together. Watcher settings belong in `/etc/default/essentia-tagger`. For a one-off refresh, stop the watcher first and use `--refresh-models` with the relevant selected model.

### Service Won't Start

```bash
systemctl status essentia-tagger --no-pager
journalctl -u essentia-tagger -n 100 --no-pager
systemctl cat essentia-tagger
ls -l /opt/essentia-tagger/.venv/bin/python
runuser -u essentia -- ls /var/lib/essentia-tagger/models
```

Check that the unit, environment file and virtual environment agree. A lock error can indicate another scan or watcher using the same state. Stop the overlapping process and keep SQLite on a local filesystem. Leave `scan.lock` and all SQLite companion files in place.

### Files Not Being Detected

Confirm the service account can list and read the actual Picard destination. Check the host mount, file extensions and any symbolic links. If inotify misses remote changes or hits watch limits, select polling. Long imports may need a longer `SETTLE_SECONDS`.

### Essentia Errors

Verify the installation with `.venv/bin/python -c "import essentia.standard"` from `/opt/essentia-tagger`. Run the downloader for the same models and directory as the service. Inspect the per-file error for unsupported metadata containers, ownership problems or insufficient disk space.

### High CPU Usage

Start with `WORKERS=1`. Limit the model list or set `MAEST_DURATION=30` to sample a centered portion when MAEST is selected. For a systemd CPU limit, use `systemctl edit essentia-tagger` and set the following values.

```ini
[Service]
CPUQuota=50%
```

## Managing the Service

```bash
# Start the service
systemctl start essentia-tagger

# Stop the service
systemctl stop essentia-tagger

# Restart after config changes
systemctl restart essentia-tagger

# Check status
systemctl status essentia-tagger

# View logs
journalctl -u essentia-tagger -f

# Disable auto-start
systemctl disable essentia-tagger
```

## Changing Settings On-the-Fly

Edit `/etc/default/essentia-tagger` and restart the service. For example, use `GENRES=4` and `GENRE_THRESHOLD=20` to allow up to four qualifying predictions per genre model. Changing a threshold reuses stored scores. Reload systemd when the unit itself changes.

```bash
systemctl daemon-reload
systemctl restart essentia-tagger
```

## View Logs

```bash
journalctl -u essentia-tagger -f
tail -f /var/lib/essentia-tagger/logs/tagger.log
```

## File Structure

| Path | Purpose |
| --- | --- |
| `/opt/essentia-tagger/src` | Application scripts, tagger package and manifest |
| `/opt/essentia-tagger/.venv` | Service virtual environment |
| `/etc/systemd/system/essentia-tagger.service` | Installed service definition |
| `/etc/default/essentia-tagger` | Site-specific environment |
| `/var/lib/essentia-tagger/models` | Model pairs and optional genre map |
| `/var/lib/essentia-tagger/analysis.sqlite3` | Results, identities, pending files and field history |
| `/var/lib/essentia-tagger/logs` | Rotating scanner log |
| `/var/lib/essentia-tagger/exports` | Optional external predictions and vectors |

## Workflow Summary

1. Load, match and save music in Picard.
2. Picard moves it to the final destination. The watcher waits for a stable file.
3. Essentia reuses existing predictions and runs any missing analyses.
4. Review results in SQLite or exports. If writes are enabled, reload the files in Picard or rescan the album in your music player.

## Quick Reference Card

```bash
systemctl status essentia-tagger
journalctl -u essentia-tagger -f
systemctl restart essentia-tagger
```

For a manual directory scan, stop the watcher first. Adjust the music path and model options as needed. Restart the watcher after reviewing the command's exit status and logs.

```bash
systemctl stop essentia-tagger
cd /opt/essentia-tagger
runuser -u essentia -- .venv/bin/python src/tag_music.py /music --auto --model-dir /var/lib/essentia-tagger/models --data-dir /var/lib/essentia-tagger --write none
systemctl start essentia-tagger
```
