# Running alongside Lidarr, MusicBrainz Picard and Navidrome

## Who owns each tag?

Use `WRITE_MODE=none` with `MUSIC_ACCESS=ro` for a Lidarr-managed library that only needs analysis, recommendations or exports. In this mode there is no file update for Lidarr to react to. SQLite tracks model completion even if all standard tags were already present when the application first saw the song.

| Write mode | Behavior |
| --- | --- |
| `none` | Save analysis externally. Keep the media read-only. |
| `missing` | Fill each absent native or model-specific field once. Keep populated fields intact. |
| `custom` | Use the same fill-once rule in a separate namespace, for example `ESSENTIA_PREDICTED_GENRE`. These custom fields may require client-specific mapping. |

For a native mood trial, use copies in a disposable folder. Check the proposed values with the library still mounted read-only.

```bash
docker compose run --rm essentia-tagger scan --write missing --fields MOOD --dry-run
```

To actually write the trial, point `MUSIC_DIR` at those copies and set `MUSIC_ACCESS=rw`. For a one-shot edit keep the background watcher stopped and run

```bash
docker compose run --rm essentia-tagger scan --write missing --fields MOOD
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
python tag_music.py /music --auto --watch poll --poll-interval 300 --settle 20 --scan-jobs 4 --workers 1
```

- **NAS and CIFS** use polling. Every pass walks the selected trees, with directory listings distributed across `--scan-jobs` threads. Unchanged files with the same completed analysis and output settings skip hashing and inference. Mount only the desired root.
- **Local Linux filesystems** can use `--watch inotify` with `inotifywait`. A timeout reconciles missed events.
- **Startup and retries** include existing files. New and changed paths must keep the same size, timestamps and inode across the settling interval. A long paused transfer can still appear stable. Prefer atomic import moves or increase the interval. Failed files are logged and retried on subsequent passes.
- **Workers** use the same engine for single and multiprocess operation. One parent writes SQLite and tags. `--workers 0` selects up to four workers, or two for MAEST. Each loads separate model instances. Start with one worker for GPU or constrained memory.
- **Logs** are kept at `DATA_DIR/logs/tagger.log` with four rotated copies. `--quiet` suppresses informational console output. `--dry-run` can create logs and initialize the database schema but saves no predictions, exports or tag changes.

For systemd, edit `essentia-tagger.service` to match your service account, paths and virtual environment. Install the models as that account under the configured model directory. The example unit uses `/opt/essentia-tagger/essentia_watcher.sh` and optional overrides from `/etc/default/essentia-tagger`. Set `WATCH_DIR` to Picard's or Lidarr's final destination.
