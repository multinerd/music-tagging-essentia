# Analysis database and similarity search

The SQLite database is `DATA_DIR/analysis.sqlite3`. Use a local filesystem for the database, its write-ahead log and shared memory. Keep all three on the same machine. Music can live on a NAS. For an offline consumer on another host, use SQLite's backup facility to produce a consistent snapshot on local disk and transfer that snapshot.

```bash
sqlite3 data/analysis.sqlite3 ".backup 'data/analysis-snapshot.sqlite3'"
```

## What is cached?

| Table or view | Contents |
| --- | --- |
| `files` | Last known path, filesystem signature, audio ID and fingerprint of the last successful processing settings |
| `results` | One row per audio ID, model and revision, with all unfiltered track-level scores as JSON and an optional binary vector |
| `model_versions_used` | Model identity, duration setting, Essentia package version and applicable weights and metadata hashes |
| `embeddings` | View joining file paths and audio IDs with available vectors and revisions |
| `handled` | Previously handled fields, their values at the time and whether they were preserved or written |
| `pending`, `failures` | Watcher settling state and unresolved errors |

The audio ID is SHA-256 of the first encoded audio stream's packet data. FFmpeg reads the complete stream using stream copy for identity. A metadata-only edit can reuse cached model results. A re-encode usually gets a new ID. Multiple known paths can share the same result. Paths are retained when a mount goes offline or a file disappears. A consuming application should match them to its current library.

`--max-duration 300` analyzes the first 300 seconds. `--max-duration 0` removes the cap. Essentia's normal loader may decode the entire track before analysis is limited. Video uses FFmpeg to select the first audio stream explicitly. FFmpeg is also the in-memory decoder fallback if normal audio loading fails.

Changing the duration, model inputs or model build changes the relevant revision. Thresholds, field choices and genre aliases can be changed without recomputing the saved scores. New classifiers may need to extract frame-level features again because only the mean vector is retained. `--verify-audio` forces a packet check even if file attributes match. `--force` recomputes selected analyses. If an analysis fails, successful model outputs remain available and the path stays incomplete. A failed write can be retried using the cache.

## Queries for local review

List coverage before choosing a vector revision.

```sql
SELECT v.model, v.duration_seconds, v.package_version, v.revision,
       count(*) AS distinct_audio
FROM results AS r JOIN model_versions_used AS v USING (revision)
GROUP BY v.revision
ORDER BY v.model, distinct_audio DESC;
```

Show the most likely unfiltered Jamendo moods per track for a given revision. Bind `:revision` to the mood model revision you selected above.

```sql
WITH ranked AS (
  SELECT f.path, j.key AS mood, j.value AS score,
         row_number() OVER (PARTITION BY f.path ORDER BY j.value DESC) AS position
  FROM files AS f JOIN results AS r USING (audio_id)
  CROSS JOIN json_each(r.predictions) AS j
  WHERE r.model = 'mtg_jamendo_moodtheme' AND r.revision = :revision
)
SELECT path, mood, round(100 * score, 2) AS pct
FROM ranked WHERE position <= 5 ORDER BY path, position;
```

Inspect failures and recorded field decisions.

```sql
SELECT path, reason, datetime(updated,'unixepoch') AS last_failure FROM failures;
SELECT path, field, action, last_seen FROM handled ORDER BY updated DESC LIMIT 25;
```

## Exporting complete predictions

```bash
python src/tag_music.py /music --models default --cached-only --export json txt npy
python src/tag_music.py /music/track.flac --models embedding --embedding-out /analysis/track.npy
```

Exports go to `DATA_DIR/exports` or the supplied `--export-dir`. File names use a hash of the absolute source path to avoid song-name collisions. Another export of the same path replaces the corresponding files in that destination. Choose a different external directory to preserve a previous comparison.

JSON includes the path, audio ID, model revisions, duration settings, raw track-level predictions, proposed fields and evidence. With both tempo estimates available, JSON and TXT also include the BPM ratio and agreement status. Proposed values can differ from retained file tags. TXT lists the model results in readable form. NPY contains the pooled vector in NumPy format. No export is required to search similar music.

## Similar tracks and a future Navidrome plugin

```bash
python src/tag_music.py /music --models embedding
python src/tag_music.py --similar /music/track.flac --limit 15
```

Use the same `--data-dir`, track path, package and `--max-duration` setting for both commands. Results are ranked by cosine similarity and include one existing path per other audio ID. This is an exact scan over the stored vectors. Scores measure relative similarity. They cannot measure the percentage of identical audio.

Each mean-pooled Discogs EffNet vector contains 1,280 little-endian float32 values (5,120 bytes). For a plugin or external index, bind one embedding revision to the following query.

```sql
SELECT audio_id, path, vector FROM embeddings WHERE revision = :revision;
```

Read each blob with `numpy.frombuffer(blob, dtype="<f4")`, normalize by its nonzero Euclidean norm and rank by dot product against a normalized seed. Deduplicate by audio ID, map container paths to Navidrome song IDs, and filter out unavailable tracks. For large libraries, precompute neighbors or build an index per revision. An average of normalized favorites, normalized again, can seed a playlist. Optionally rerank by key or tempo. These vectors are useful across genre boundaries, but averaging discards time order and can hide transitions.

A generator needs a compatible conditioning interface. [MusicGen-Style](https://github.com/facebookresearch/audiocraft/blob/main/docs/MUSICGEN_STYLE.md) uses a short reference audio excerpt with its own encoder. You can use the saved genre, tempo, instrumentation and mood as prompt ingredients, then analyze generated candidates and compare their vectors with the reference. An EffNet vector alone does not encode a playable recording or an exact melody.

### Targeted refresh

`--refresh-models percival` recomputes that selected model while reusing other selected cached results. The Percival implementation revision automatically excludes previous Percival results from current lookups. Historical rows remain intact. Scan and watcher processes sharing a data directory use an advisory `scan.lock` file. Do not remove it while a process is running.
