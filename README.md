# Essentia to Metadata

Analyze a music library locally, compare model predictions and find similar tracks. By default, the application saves results in SQLite and leaves media files untouched. The Docker Compose example also mounts the library read-only.

- [Models, custom genres and tuning](MODELS.md)
- [Lidarr, Picard, tags and NAS monitoring](PICARD_AUTOMATION_SETUP.md)
- [SQLite queries, exports and similar tracks](DATA.md)
- [Fork decisions and settings for review](INTEGRATION.md)

## First run with Docker Compose

Use a small folder of representative music first. On a Linux x86-64 host, extract the ZIP and enter the source directory. If you want the Git history, follow the Git instructions below instead.

```bash
cd Essentia-to-Metadata
cp .env.example .env
mkdir -p music models data
id
```

Set `MUSIC_DIR` in `.env` to the folder to scan, or put sample copies in `./music`. Set `PUID` and `PGID` to the IDs that can read your files and write to `./models` and `./data`. Keep `DATA_PATH` on local disk, even if the music is on a NAS. Leave `MUSIC_ACCESS=ro` and `WRITE_MODE=none` for the first scan.

```bash
./docker-image.sh build cpu
docker compose run --rm essentia-tagger --download default
docker compose run --rm essentia-tagger scan
```

The default run saves Discogs EffNet embeddings, genre predictions and mood/theme predictions. Check `data/logs/tagger.log` and `data/analysis.sqlite3`. No per-song files are created unless you request exports. To compare the full catalog on the sample folder, run

```bash
docker compose run --rm essentia-tagger --download all
docker compose run --rm essentia-tagger scan --models all --genre-format split --export json txt npy
docker compose run --rm essentia-tagger --similar "/music/Artist/Album/Song.flac" --limit 10
```

Use the actual container path of one of the analyzed songs for the last command. The full download is about 378 MiB. All inference runs locally. Only explicit model downloads contact the [Essentia model server](https://essentia.upf.edu/models.html). Rebuilds reuse the mounted models and database.

To preview which native fields could be filled using the default cached results, run

```bash
docker compose run --rm essentia-tagger scan --cached-only --write missing --fields MOOD --dry-run
```

To monitor after the initial scan, set `MODELS` to the groups or IDs you want to keep running, then start one service.

```bash
docker compose --profile cpu up -d
docker compose logs -f essentia-tagger
docker compose --profile cpu down
```

The first two commands start the watcher and follow its logs. Exit the log viewer with Ctrl+C. The last command stops the service. The optional GPU profile uses `./docker-image.sh build gpu`, service `essentia-tagger-gpu` and profile `gpu`. It requires an NVIDIA runtime and compatible hardware. Verify device use on the target host. Use CPU for Intel integrated graphics.

## Native Linux installation

Use Python 3.12 on x86-64 Linux with a virtual environment. On Debian or Ubuntu install FFmpeg and, for MKV metadata and event monitoring, MKVToolNix and inotify-tools.

```bash
sudo apt-get install ffmpeg mkvtoolnix inotify-tools python3-venv libgomp1
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --only-binary=:all: -r requirements.txt
python tag_music.py --list-models
python tag_music.py --download default
python tag_music.py /path/to/music --auto --key --bpm percival --genre-format split
python tag_music.py --help
```

Native commands use `MODEL_DIR` (default `~/essentia_models`) and `DATA_DIR` (default `~/.local/share/essentia-tagger`). The equivalent flags are `--model-dir` and `--data-dir`. Native CLI invocations do not load Compose's `.env` automatically.

Run `python tag_music.py` from a terminal for an interactive picker or pass one or more paths **before** list options such as `--models`. Use `--library /path/to/music` to save a starting folder and scan it. `--single-file` requires one file. For large batches, pass a newline-delimited list or a NUL-delimited list generated outside the library.

```bash
find /path/to/music -type f -iname '*.flac' -print0 > /tmp/essentia-paths.list
python tag_music.py --file-list /tmp/essentia-paths.list --workers 2 --auto
```

Use paths as seen by the running process. The CLI returns nonzero if any input, requested analysis, export or tag edit fails in a one-shot scan. Check the per-path error and retry after resolving it.

## Local image builds and Docker Hub

Set a repository in your own namespace and choose a release version. You can replace `both` with `cpu` or `gpu`. Only the explicit push command publishes images.

```bash
IMAGE=yourname/essentia-to-metadata
VERSION=0.1.0
./docker-image.sh build both "$IMAGE" "$VERSION"
docker login
./docker-image.sh push both "$IMAGE" "$VERSION"
```

For those examples, configure the deployment host with `DOCKERHUB_IMAGE=yourname/essentia-to-metadata` and `IMAGE_VERSION=0.1.0`. The service selects `0.1.0-cpu` or `0.1.0-gpu`. Run `docker compose --profile cpu pull` before starting the CPU service. Optional push flags are `PUSH_LATEST=1` for floating flavor tags and `SIGN_IMAGES=1` for digest signing with a configured Cosign installation. The image helper reads its arguments directly. Compose reads `.env`.

## Using the bundled Git history

The release ZIP contains a plain source directory and a separate Git bundle. From their parent directory, use the following to create a history-preserving working copy.

```bash
git clone -b integration Essentia-to-Metadata.bundle essentia-work
cd essentia-work
git remote rename origin bundle
git remote add upstream https://github.com/WB2024/Essentia-to-Metadata.git
```

The branch is local. To publish to a GitHub fork you own, add its URL as `origin` and push the `integration` branch when ready.

## Licensing

The upstream MIT license is in [LICENSE](LICENSE). The Docker images install third-party software including Essentia. Review [Essentia licensing](https://essentia.upf.edu/licensing_information.html), individual model metadata and dependency terms before redistributing an image or using these models commercially. Weights are stored separately from the source and images.

### Tempo and scan diagnostics

With `--bpm both`, TempoCNN is the default primary BPM and Percival is retained separately. Set `BPM_PRIMARY` in the Docker environment or use `--bpm-primary percival` to override it. Both estimator-specific BPM fields are retained. JSON/TXT exports include tempo agreement diagnostics. Scans report cached, full and partial counts; ETA uses full-track inference timings and assumes remaining tracks are uncached. Set `MAEST_DURATION=30` (or `--maest-duration 30`) to benchmark a centered 30-second sample independently of other models. Zero preserves full analysis. Changing this setting invalidates only MAEST when it changes the effective duration. MAEST logs predictor setup and inference separately.
