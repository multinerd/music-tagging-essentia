# [![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-Support-yellow?logo=buy-me-a-coffee)](https://buymeacoffee.com/succinctrecords)

# 🎸 Essentia Music Tagger

**Intelligent audio analysis and automatic genre/mood tagging for your music library**

Analyze your music collection locally using [Essentia](https://essentia.upf.edu/), an audio analysis library from the Music Technology Group. Compare predictions, find similar tracks and optionally write tags. By default, results stay in SQLite and the Compose example mounts your music read-only.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![Essentia](https://img.shields.io/badge/Essentia-2.1b6-green.svg)](https://essentia.upf.edu/)

- [Models, custom genres and tuning](MODELS.md)
- [Lidarr, Picard, tags and NAS monitoring](PICARD_AUTOMATION_SETUP.md)
- [SQLite queries, exports and similar tracks](DATA.md)
- [Fork decisions and settings for review](INTEGRATION.md)

---

## ✨ Features

- 🎯 **Audio-based analysis** uses the first audio stream of each track or video. No track lookup is needed.
- 🎼 **Selectable genre models** include Discogs-EffNet (400 styles), MAEST (519 styles) and MTG-Jamendo (87 labels).
- 🎓 **Trainable custom genres** let you teach the tagger new genres from your music collection.
- 🗺️ **Genre mapping** lets you rename and hide labels, or separate parents and subgenres.
- 😊 **Mood detection** combines Jamendo moods and themes with optional individual classifiers.
- 🎚️ **Additional analyses** cover key, two BPM estimators, instruments, timbre, voice, danceability, listening characteristics and general audio tags.
- 📂 **Default library path** and an arrow-key folder browser support multiple selections.
- 🔄 **Batch processing** accepts files, directories and path lists. SQLite records progress for each model.
- 📝 **Logging and exports** include rotating logs, JSON and TXT predictions and NPY vectors.
- 🏷️ **Native metadata** supports multiple values in MP3 and FLAC, plus format-specific fields in other containers including MP4 and MKV.
- 🧪 **Dry run mode** previews changes. A separate database-only mode saves predictions without editing media.
- 🐳 **Docker support** includes a CPU image and an optional NVIDIA image.
- 🤖 **Automation support** includes unattended scans, NAS polling and a systemd watcher for files saved by MusicBrainz Picard.

---

## 🎵 How It Works

1. **Load audio.** The scanner identifies the encoded audio and checks for cached results. A metadata edit can reuse the same predictions.
2. **Extract features.** EffNet supplies shared features for many classifiers. MAEST, key and tempo estimation use the audio directly.
3. **Run models.** The selected analyses fill missing results. SQLite keeps unfiltered scores, so you can try different thresholds without rerunning inference.
4. **Review or write tags.** Choose which fields the program can fill. Existing values stay protected by default.

After the initial model download, all analysis works offline.

### Example Predictions

An alternative rock track might score 32% for Alternative Rock, 23% for Indie Rock and 22% for Brit Pop. At the default cutoffs, mood scores of 2.3% for Energetic and 1.8% for Dark also qualify.

| Field | Proposed values |
| --- | --- |
| `GENRE` | `Rock - Alternative Rock`, `Rock - Indie Rock`, `Rock - Brit Pop` |
| `MOOD` | `Energetic`, `Dark` |

Each value is separate. With `--genre-format split` the three styles share one `Rock` parent.

---

## 🚀 Quick Start

### Prerequisites

- Linux on x86-64, with Docker Compose or a Python 3.12 virtual environment.
- About 23 MiB for the default model files or 378 MiB for the full catalog. Allow extra space for the database and any exports.
- FFmpeg for stream identification and decoding. Native installs also use MKVToolNix for MKV editing and inotify-tools for local event monitoring.

### Installation

Start in the root of your working copy. For a container install, skip to the Docker section. On Debian or Ubuntu, use a compatible Python interpreter and install its venv package.

```bash
sudo apt-get install ffmpeg mkvtoolnix inotify-tools python3-venv libgomp1
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r src/requirements.txt
.venv/bin/python src/tag_music.py --list-models
.venv/bin/python src/tag_music.py --download default
```

Activate the environment for the following native commands. In Fish use `source .venv/bin/activate.fish`. In Bash use `source .venv/bin/activate`.

Native commands use `MODEL_DIR` (default `~/essentia_models`) and `DATA_DIR` (default `~/.local/share/essentia-tagger`). The equivalent flags are `--model-dir` and `--data-dir`. Native CLI invocations do not load Compose's `.env` automatically.

### First Run

```bash
python src/tag_music.py
```

Select your music directory, models and write mode. Accept the initial preview to inspect the results. To save predictions without changing media, choose `none` and answer `n` at the preview prompt. For the same database-only scan from the command line, run

```bash
python src/tag_music.py /path/to/music --auto --key --bpm percival --genre-format split
```

---

## 🐳 Docker

### CPU mode

Run these commands from the repository root. `--project-directory .` keeps the local `.env`, `music`, `models` and `data` paths relative to that root. The Compose file and templates live under `docker/`. You can check the resolved configuration with `docker compose --project-directory . -f docker/docker-compose.yml --profile cpu config` after creating `.env`.

Start with a small folder of representative music. In a fresh checkout, choose one template for your local `.env`. The default template uses three analyses. The optional `docker/.env.evaluation.example` selects every built-in analysis, both tempo estimators, split genres and unlimited duration. Keep an existing `.env` when upgrading.

```bash
cp -n docker/.env.example .env
mkdir -p music models data
id
```

The following commands assume the default template. For the evaluation template, copy `docker/.env.evaluation.example` instead and use `--download all` before the first scan.

Set `MUSIC_DIR` in `.env` to the folder to scan, or put sample copies in `./music`. Set `PUID` and `PGID` to the IDs that can read your files and write to `./models` and `./data`. Keep `DATA_PATH` on local disk, even if the music is on a NAS. Leave `MUSIC_ACCESS=ro` and `WRITE_MODE=none` for the first scan.

```bash
./docker/docker-image.sh build cpu
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger --download default
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger scan
```

The default run saves Discogs EffNet embeddings, genre predictions and mood/theme predictions. Check `data/logs/tagger.log` and `data/analysis.sqlite3`. No per-song files are created unless you request exports. To compare the full catalog on the sample folder, run

```bash
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger --download all
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger scan --models all --genre-format split --export json txt npy
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger --similar "/music/Artist/Album/Song.flac" --limit 10
```

Use the actual container path of one of the analyzed songs for the last command. The full download is about 378 MiB. All inference runs locally. Only explicit model downloads contact the [Essentia model server](https://essentia.upf.edu/models.html). Rebuilds reuse the mounted models and database.

To preview which native fields could be filled using the default cached results, run

```bash
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger scan --cached-only --write missing --fields MOOD --dry-run
```

To monitor after the initial scan, set `MODELS` to the groups or IDs you want to keep running, then start one service.

```bash
docker compose --project-directory . -f docker/docker-compose.yml --profile cpu up -d
docker compose --project-directory . -f docker/docker-compose.yml --profile cpu logs -f essentia-tagger
docker compose --project-directory . -f docker/docker-compose.yml --profile cpu down
```

Exit the log viewer with Ctrl+C. The last command stops the watcher. Keep one scan or watcher per data directory. The `scan` and `watch` presets read analysis settings from the environment. Direct commands such as `--similar` take CLI options, so add `--max-duration 0` when querying a full-length evaluation scan.

To process a single track with explicit settings, use its path inside the container.

```bash
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger /music/song.flac --auto --single-file --write none
```

### GPU mode (NVIDIA)

The GPU image uses CUDA 11.8 and cuDNN 8. Install the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html) and verify device use on your host. Use the CPU profile for Intel integrated graphics.

```bash
./docker/docker-image.sh build gpu
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger-gpu --download default
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger-gpu scan
```

Use `--profile gpu` for the GPU watcher.

### Local image builds and Docker Hub

Choose a repository in your Docker Hub namespace. Replace `both` with `cpu` or `gpu` for one image. Only the explicit push command publishes images.

```bash
./docker/docker-image.sh build both yourname/essentia-to-metadata 1.0.6
docker login
./docker/docker-image.sh push both yourname/essentia-to-metadata 1.0.6
```

For those examples, configure the deployment host with `DOCKERHUB_IMAGE=yourname/essentia-to-metadata` and `IMAGE_VERSION=1.0.6`. The service selects `1.0.6-cpu` or `1.0.6-gpu`. Run `docker compose --project-directory . -f docker/docker-compose.yml --profile cpu pull` before starting the CPU service. Optional push flags are `PUSH_LATEST=1` for floating flavor tags and `SIGN_IMAGES=1` for digest signing with a configured Cosign installation. The image helper reads its arguments directly. Compose reads `.env`.

---

## 🤖 Command Line / Automation Mode

Place paths before list options such as `--models`. Use `--auto` for unattended jobs.

```bash
# Basic automated mode
python src/tag_music.py /path/to/music --auto

# Process a single file (e.g., from a file watcher)
python src/tag_music.py /path/to/song.flac --auto --single-file

# Custom settings
python src/tag_music.py /path/to/music --auto \
    --genres 4 \
    --genre-threshold 20 \
    --mood-threshold 1 \
    --genre-format child_only \
    --write missing --fields GENRE MOOD --dry-run

# Dry run for testing
python src/tag_music.py /path/to/music --auto --dry-run
```

For large batches, pass a newline-delimited or NUL-delimited list generated outside the library.

```bash
find /path/to/music -type f -iname '*.flac' -print0 > /tmp/essentia-paths.list
python src/tag_music.py --file-list /tmp/essentia-paths.list --workers 2 --auto
```

Use paths as seen by the running process. The CLI returns nonzero if any input, requested analysis, export or tag edit fails in a one-shot scan. Check the per-path error and retry after resolving it.

### CLI Arguments Reference

| Argument | Short | Description | Default |
|----------|-------|-------------|---------|
| `--auto` | `-a` | Non-interactive mode | - |
| `--single-file` | `-f` | Process single file | - |
| `--model BACKEND` | `-m` | Select `effnet` or `maest` | effnet |
| `--genres N` | `-g` | Number of genres | 3 |
| `--genre-threshold PCT` | `-gt` | Genre confidence % | 15 |
| `--genre-format STYLE` | `-gf` | Format style | parent_child |
| `--custom-model PREFIX` | - | Custom genre model (or `none`) | auto-detect |
| `--custom-threshold PCT` | - | Custom genre confidence % | 50 |
| `--custom-only` | - | Exclude built-in genre models | - |
| `--genre-map FILE` | - | Genre alias/hide map (or `none`) | auto-detect |
| `--no-genres` | - | Disable genre analysis | - |
| `--no-moods` | - | Disable mood analysis | - |
| `--mood-threshold PCT` | `-mt` | Mood confidence % | 0.5 |
| `--dry-run` | `-d` | Preview without saving predictions, exports or edits | - |
| `--overwrite` | `-o` | Replace selected predictions in a write mode | - |
| `--quiet` | `-q` | Minimal output | - |
| `--workers N` | `-w` | Parallel workers (1 = sequential) | 1 |
| `--max-duration SECS` | - | Seconds of audio analyzed per track (0 = all) | 300 |
| `--log-dir DIR` | - | Log file directory | DATA_DIR/logs |
| `--model-dir DIR` | - | Essentia models directory | ~/essentia_models |
| `--library DIR` | - | Set & save default library path | - |
| `--models ID ...` | - | Select models or groups | default |
| `--moods N` | - | Maximum Jamendo mood/theme values | 5 |
| `--key` | - | Add key detection | off |
| `--bpm MODE` | - | `percival`, `tempocnn`, `both` or `none` | off |
| `--bpm-primary NAME` | - | Preferred estimate for `BPM` | tempocnn |
| `--maest-duration SECS` | - | Centered MAEST sample within the analysis window | 0 |
| `--write MODE` | - | `none`, `missing` or `custom` | none |
| `--fields NAME ...` | - | Allowlist for metadata writes | All selected fields |
| `--confidence-tags` | - | Add paired confidence fields when writing | off |
| `--data-dir DIR` | - | SQLite, state, logs and exports | ~/.local/share/essentia-tagger |
| `--export FORMAT ...` | - | `json`, `txt` and/or `npy` | off |
| `--watch MODE` | - | `poll` or `inotify` | off |

Use `python src/tag_music.py --help` for all options. `--library /path/to/library` saves the root in `DATA_DIR/library.txt` and scans it. `--list-models` shows the inventory. `--download all` verifies or retrieves all 25 model pairs.

---

## 🧠 Choosing a Genre Model

Use `--model effnet` or `--model maest` to select one Discogs backend. To compare them and Jamendo, download the relevant models first.

| | `effnet` (default) | `maest` | `mtg_jamendo_genre` |
| --- | --- | --- | --- |
| Input | EffNet features | 30-second audio patches | EffNet features |
| Classes | 400 Discogs styles | 519 Discogs styles | 87 labels |
| Field when combined | `GENRE` | `GENRE_MAEST` | `GENRE_JAMENDO` |

MAEST covers all 400 Discogs styles in the EffNet head and 119 more. Additional examples include Footwork, UK Funky, Ghettotech, Glitch Hop, Kwaito, Favela Funk, Bachata, Bhangra and Gamelan. Both Discogs classifiers include Hip Hop Trap.

```bash
python src/tag_music.py --download default maest mtg_jamendo_genre
python src/tag_music.py /path/to/music --auto --model maest
python src/tag_music.py /path/to/music --models default maest mtg_jamendo_genre --genre-format split
```

Start with one worker for MAEST. Each analysis process loads its own copy.

---

## 🎓 Custom Genres — Amapiano, Gqom, Afro House & Friends

Train a classifier from your own crates. Make one folder per genre, for example `training/Amapiano`, `training/Gqom`, `training/Afro House` and `training/3 Step`. Aim for at least 20 representative tracks per genre. Put a varied sample of unrelated music in `training/Other` for negative examples. Background labels never become tags.

```bash
python src/tag_music.py --download embedding
python src/train_custom_genres.py /path/to/training
python src/tag_music.py /path/to/music --auto
```

The trainer reuses Discogs-EffNet vectors, groups identical audio and learns a classifier per label. One track can have several labels. Check the validation counts for each genre and listen to unfamiliar artists before writing tags. Custom results that pass the cutoff appear first in `GENRE`, followed by the primary model's results.

The native CLI detects `custom_genres.json` and `custom_genres.npz` in the model directory when you omit `--models`. With Compose, add `custom` to `MODELS`. Match training and inference durations. See [the training guide](MODELS.md#train-your-own-genres) for validation and Docker commands.

```bash
# Use custom genres alongside the default mood analysis
python src/tag_music.py /path/to/music --auto --custom-only

# Stricter threshold, custom model stored elsewhere
python src/tag_music.py /path/to/music --auto \
    --custom-model ~/models/dj_genres --custom-threshold 70

# Ignore an auto-detected custom model for this run
python src/tag_music.py /path/to/music --auto --custom-model none
```

**DJ tip** — Export genre playlists to separate folders and point the trainer at their parent directory. Retrain when you refine your crates.

---

## 🗺️ Genre Mapping

Rename model labels to *your* vocabulary and hide labels you never want, with a JSON file.

```json
{
  "aliases": {
    "Electronic---Drum n Bass": "Drum & Bass",
    "Electronic---Tech House": "Tech House",
    "Hip Hop---Favela Funk": "Baile Funk",
    "Electronic---Footwork": "Footwork / Juke",
    "Electronic---Juke": "Footwork / Juke"
  },
  "hide": ["Non-Music---Interview", "Non-Music---Dialogue"]
}
```

- Keys match raw or formatted labels, ignoring case. Raw aliases take precedence. Aliased duplicates merge into one value.
- Copy [config/genre_map.example.json](config/genre_map.example.json) to `~/essentia_models/genre_map.json` for automatic detection, or pass `--genre-map /path/to/map.json`. Compose uses `/models/genre_map.json`.
- With `split` a full-label alias replaces the child. The parent can have a separate alias. For other formats a full-label alias replaces the whole value.
- Use `--genre-map none` to disable mapping. Built-in display normalization can still apply. The JSON export retains the original labels.

The optional map is designed for `--genre-format split`. It includes all 519 MAEST labels, covering all 400 EffNet styles, and starts with an empty `hide` list. Jamendo's 87 labels are listed separately as a reference. `GENRE_JAMENDO` uses built-in formatting. To keep the default formatting for an individual style, remove its full-label alias.

For a compact display in a DJ browser, try `--genre-format child_only --genres 2`. Reload tags after a write.

---

## 🎵 MusicBrainz Picard Automation

When Picard saves or moves files into your music directory, the watcher can detect them, wait for them to settle and save the analysis. Enable selective writing only for fields you want Essentia to manage.

See **[PICARD_AUTOMATION_SETUP.md](PICARD_AUTOMATION_SETUP.md)** for the systemd service, polling, local events, Lidarr coexistence and Navidrome guidance.

---

## 📖 Detailed Usage

### Interactive Configuration

#### Default Library Path

Run `python src/tag_music.py` in a terminal. Accept the displayed path, type a directory, or press `b` and Enter to open the browser. The default is the current directory until you save a library path with `--library`. Keep the data and export directories outside your music tree.

#### Interactive Folder Browser

| Key | Action |
| --- | --- |
| ↑ / ↓ | Move selection up or down |
| Enter | Open a folder, select this folder or confirm the selected folders with Done |
| Space | Select or deselect a folder |
| Backspace | Go up one directory within the library |
| q | Cancel |

#### Analysis Mode

At the model prompt, use the default group, one model ID or several space-separated groups. For genres only use `genre_discogs400`. For moods only use `mtg_jamendo_moodtheme` or `moods`. Dependencies load automatically. Choose `none`, `missing` or `custom` as the write mode and confirm whether to preview. Supply thresholds, worker count and other options on the command line.

### Example Session

With `/music` saved as the default library, an interactive preview might look like this.

```text
Library path [/music] or b to browse: /music/2Pac
Groups: default, all, moods, characteristics, listening, autotags
Models or groups [default]: default
Write mode (none, missing, custom) [none]: missing
Preview only? [Y/n] y
```

## 🎛️ Configuration Guide

### Confidence Thresholds

For Discogs genres, start at **15%**. A **25%** threshold usually returns fewer genres and **5%** includes weaker suggestions. Jamendo themes tend to have lower scores. Try **0.5%** first and **1–3%** for fewer values. Use `--genres` and `--moods` to cap the number of qualifying predictions.

After a default scan you can compare different settings without recalculating scores.

```bash
python src/tag_music.py /path/to/music --cached-only --genre-format split --moods 5 --mood-threshold 2 --dry-run
```

### Tag Formatting Examples

| Raw Prediction            | parent_child              | child_parent              | child_only         |
| ------------------------- | ------------------------- | ------------------------- | ------------------ |
| `Rock---Alternative Rock` | `Rock - Alternative Rock` | `Alternative Rock - Rock` | `Alternative Rock` |
| `Hip Hop---Gangsta`       | `Hip Hop - Gangsta`       | `Gangsta - Hip Hop`       | `Gangsta`          |
| `Electronic---Techno`     | `Electronic - Techno`     | `Techno - Electronic`     | `Techno`           |

Use `raw` for the model label or `split` to store `Rock` and `Alternative Rock` independently. The examples assume no user map.

---

## 📁 Output

### Tags Written

Use `--write missing` to fill absent fields once or `--write custom` for `ESSENTIA_PREDICTED_*` fields. Restrict edits with `--fields MOOD BPM INITIALKEY`. An analysis can succeed even when the log says `wrote=nothing`.

| Format | Genre | Mood | Key | BPM |
| --- | --- | --- | --- | --- |
| MP3 and ID3-backed files | `TCON` | `TMOO` | `TKEY` | `TBPM` |
| FLAC, Ogg Vorbis, Opus | `GENRE` | `MOOD` | `INITIALKEY` | `BPM` |
| M4A, MP4, M4V | `©gen` | iTunes freeform `MOOD` | iTunes freeform `initialkey` | `tmpo` |
| MKV | Global `GENRE` | Global `MOOD` | Global `INITIALKEY` | Global `BPM` |
| WMA | `WM/Genre` | `WM/Mood` | `WM/InitialKey` | `WM/BeatsPerMinute` |
| APEv2 | `GENRE` | `MOOD` | `INITIALKEY` | `BPM` |

FLAC uses repeated values. MP3 uses multi-value ID3v2.4 text frames and may upgrade older ID3 versions. `--confidence-tags` writes separate JSON evidence for values that are actually written. Comments stay intact. See [write safety and storage](PICARD_AUTOMATION_SETUP.md#write-safety-and-storage) before enabling edits.

### Log Files

Look for `DATA_DIR/logs/tagger.log` or choose `--log-dir`. The program keeps four rotated copies. Progress distinguishes full, partial and cached work. `--quiet` hides informational console messages. For all unfiltered scores, consult SQLite or request exports.

### SQLite, exports and similar tracks

```bash
python src/tag_music.py /path/to/music --models default --export json txt npy
python src/tag_music.py --similar /path/to/music/song.flac --limit 10
```

Use the same duration and data directory as the original analysis. JSON includes proposed fields, scores and model revisions. TXT lists results. NPY stores the mean embedding. These files go under `DATA_DIR/exports` unless you select another external directory. [DATA.md](DATA.md) includes SQL examples, backups and a Navidrome similarity workflow.

## 🎓 Understanding the Models

### Discogs-400 (`effnet`, default)

An EfficientNet-based CNN extracts features for the genre head, which scores 400 Discogs styles. Examples include `Hip Hop---Gangsta`, `Rock---Shoegaze` and `Electronic---Deep House`.

### MAEST Discogs-519 (`maest`, optional)

The Music Audio Efficient Spectrogram Transformer predicts 519 Discogs23 styles from audio. Its weights take about 332 MiB. Short tracks use repeated audio to complete a patch.

### Custom Genre Models

The trainer fits independent logistic classifiers over Discogs-EffNet embeddings. It can assign multiple genres to one track. Use `--custom-threshold` to adjust the default 50% cutoff.

### MTG-Jamendo Mood Model

The multi-label mood/theme classifier scores 56 labels. A result can include both a mood such as `Happy` and a use such as `Film`. Use the `moods` group to compare seven additional classifiers independently.

### Discogs-EffNet Embeddings

The extractor receives mono audio at 16 kHz. Each cached track vector contains 1,280 float32 values. See [MODELS.md](MODELS.md) for the full classifier inventory, training and tuning.

---

## ⚡ Performance

Start with one worker. `--workers 0` selects up to four processes, or two with MAEST. Each process loads its own predictors. Use `--scan-jobs` for directory traversal. Process a representative album before estimating an entire library.

### Tempo and scan diagnostics

With `--bpm both`, `BPM` defaults to TempoCNN. `BPM_TEMPOCNN` and `BPM_PERCIVAL` retain the two results. Set `BPM_PRIMARY=percival` or `--bpm-primary percival` to change the primary field. JSON and TXT exports report agreement, small deviations, half-time, double-time and conflicts.

`--max-duration 0` removes the global cap. `MAEST_DURATION=30` or `--maest-duration 30` samples the middle 30 seconds of the available analysis window. Zero uses the whole window. A change to this setting affects only MAEST when the effective duration changes. Setup and inference timings are logged separately. ETA uses full inference timings and assumes all remaining tracks need analysis. A fully cached scan may finish without a timing estimate.

## 🛠️ Troubleshooting

### Model loading errors

Use `python src/tag_music.py --list-models` to check presence, then `python src/tag_music.py --download default` or `--download all` to verify and replace missing or incorrect files. Check `MODEL_DIR` for both the graph and its matching JSON.

### No moods above threshold

Inspect the unfiltered predictions in SQLite or a JSON export. Try a lower mood threshold such as 0.3% or 0.1% on the same cached results.

### TensorFlow warnings

Check the per-model result and the final failure count. If CUDA is unavailable, use the CPU image. For MAEST, a warning about an ignored `grad_x` attribute can appear even when all 519 scores are returned.

### Out of memory

Use a single worker, limit the analysis window, or compare a short MAEST sample. Long files may still be decoded fully before the duration limit is applied.

### Missing files or locked database

Check the container's `/music` mount and the service account's read permissions. Keep SQLite on a local filesystem. Stop any other process using the same scan directory before running another scan. Preserve the database and its WAL files.

---

## 🤝 Contributing

Contributions are welcome.

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 📜 License

The project's MIT license is in [LICENSE](LICENSE). Docker images install third-party software, including Essentia. Review [Essentia licensing](https://essentia.upf.edu/licensing_information.html), the model notices and dependency terms before distributing an image or using models commercially. Model weights are downloaded separately.

---

## 🙏 Credits

### Built With

- **[Essentia](https://essentia.upf.edu/)** - Audio analysis library by Music Technology Group
- **[Mutagen](https://mutagen.readthedocs.io/)** - Python library for audio metadata
- **[NumPy](https://numpy.org/)** - Numerical computing

### Models

- **[Music Technology Group (MTG)](https://www.upf.edu/web/mtg)** - Universitat Pompeu Fabra
- Training data includes Discogs, MTG-Jamendo, MagnaTagATune and in-house collections.
- [TempoCNN](https://github.com/hendriks73/tempo-cnn) by Hendrik Schreiber

### Inspiration

- [AcousticBrainz](https://acousticbrainz.org/) - Crowdsourced acoustic analysis
- [beets](https://beets.io/) - Music library management
- [MusicBrainz Picard](https://picard.musicbrainz.org/) - Music tagger

---

## 📚 Further Reading

- [Essentia Documentation](https://essentia.upf.edu/documentation.html)
- [MTG Models Repository](https://essentia.upf.edu/models.html)
- [Discogs Genre Taxonomy](https://www.discogs.com/help/doc/submission-guidelines-release-genres-styles)
- [Music Information Retrieval](https://musicinformationretrieval.com/)

---

## 💬 Support

For issues in this version, include the model list, version, container profile and relevant log lines in your report to the fork. The original project hosts [upstream issues](https://github.com/WB2024/Essentia-to-Metadata/issues) and [discussions](https://github.com/WB2024/Essentia-to-Metadata/discussions).

---

## 🎶 Example Use Cases

### 1. Organize Your Music Library

Group tracks by their predicted genres for better browsing in music players.

### 2. DJ / Producer Workflow

Quickly find tracks by mood/energy for mixing and production.

### 3. Music Research

Analyze genre distributions in music collections.

### 4. Playlist Generation

Use mood tags to create dynamic playlists (energetic workout mixes, relaxing evening music, etc.).

## Using the bundled Git history

The release archive includes a Git bundle with the `develop` branch and version tags. To create a separate working copy from its directory, use

```bash
git clone -b develop Essentia-to-Metadata.bundle essentia-work
cd essentia-work
git remote rename origin bundle
git remote add upstream https://github.com/priyeshj12/Essentia-to-Metadata.git
```

You can add your own fork as `origin` when ready. The release also includes patches for an existing clone. Choose one import method.

## Project layout

| Path | Contents |
| --- | --- |
| [src/](src/) | Native CLI, custom trainer, shared scan and watch entry point, Python dependencies |
| [src/tagger/](src/tagger/) | Analysis, scanning, storage, metadata writers and pinned model manifest |
| [config/](config/) | Optional genre map |
| [docker/](docker/) | Compose profiles, environment examples, CPU and GPU recipes, build and push helper |
| [systemd/](systemd/) | Native Linux service unit |

Keep `.env` and runtime directories outside version control. In a separate checkout use a separate data directory, even if the music mount is shared read-only.

## 📋 Changelog

See [CHANGELOG.md](CHANGELOG.md) for the version history. [INTEGRATION.md](INTEGRATION.md) records the reviewed forks and the origin of each feature.

**Made with ❤️ for music lovers and data nerds**

*If this project helps you, consider ⭐ starring the repo!*
