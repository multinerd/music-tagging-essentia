# Fork review and integration notes

The first integration commit, tagged `v1.0.1`, builds on [priyeshj12, a30d354](https://github.com/priyeshj12/Essentia-to-Metadata/commit/a30d35440a0645d69aac0f46c48590b52a6cba5e). That branch includes [WB2024, fe6b094](https://github.com/WB2024/Essentia-to-Metadata/commit/fe6b094) and the MAEST and custom classifier work. It keeps the upstream history and avoids adopting a second set of metadata, scanner and Docker defaults.

## Reviewed forks

The review covered 19 public forks and 27 fork branch tips. This is a snapshot. Several feature branches differ from their repository's default branch. The selected features share a common implementation here. The history preserves the base commits and records the selected features in one integration commit.

| Group | Source and relevant tip | Decision |
| --- | --- | --- |
| A | [priyeshj12](https://github.com/priyeshj12/Essentia-to-Metadata/commit/a30d354) | Base. Keep MAEST, training, mapping and shared analysis. Extend training to multiple labels. |
| B | [SuccinctRecords](https://github.com/SuccinctRecords/Essentia-to-Metadata-Experimental/commit/7692e2d) | Add the classifier catalog, TempoCNN and model selection. Verify graph and metadata downloads. |
| C | [Dakes](https://github.com/Dakes/Essentia-to-Metadata/commit/9aefde5) | Split parent and child values, use native multiple genres and an external model cache. |
| D | [NoiTheCat](https://github.com/NoiTheCat/Essentia-to-Metadata/commit/5cc7f14) | Keep multiple moods, five configurable slots and native ID3 moods. Continue discovering Opus. Review settings below. |
| E | [GuillaumeClementMontpellier](https://github.com/GuillaumeClementMontpellier/Essentia-to-Metadata/commit/d595038) | Keep native moods and optional scores. Store actual label and score pairs in a separate field. |
| F | [pscn](https://github.com/pscn/Essentia-to-Metadata/commit/696943e) | Track completed analyses independently of existing tags. Share the native ID3 writer. |
| G | [crivote](https://github.com/crivote/Essentia-to-Metadata/commit/61a92e5) | Add key, Percival BPM and format-specific writes. Defer automated tests. |
| H | [jullanggit](https://github.com/jullanggit/Essentia-to-Metadata/commit/dbc1172) | Use SQLite for per-model results and optional external JSON/TXT exports. Mount models separately. |
| I | [gdewael](https://github.com/gdewael/Essentia-to-Metadata/commit/51094d2) | Keep NPY embedding export and add SQLite storage and cosine similarity. |
| J | [twhiston](https://github.com/twhiston/Essentia-to-Metadata/commit/4d2cb12) | NAS polling, threaded traversal, batch input, persistent state and rotating logs. |
| K | [ptrcollen](https://github.com/ptrcollen/Essentia-to-Metadata/commit/db01975) | Preserve comments and check them on write. Exclude Rekordbox comment merging and new WAV RIFF editing. Defer automated tests. |
| L | [zigzag1001](https://github.com/zigzag1001/opus_Essentia-to-Metadata/commit/bd977fa) | Include FFmpeg in Docker. Decode fallback in memory. Keep Opus discovery and current WAV scope. |
| M | [hoferbeck](https://github.com/hoferbeck/Essentia-to-Metadata/commit/1cdd39b) | Provide versioned local builds, Docker Hub pushes and optional signing. No Actions workflow. |
| — | [AdrienLF](https://github.com/AdrienLF/Essentia-to-Metadata/commit/ad2552d) | Docker work already in upstream history. |
| — | [MarcinSkic](https://github.com/MarcinSkic/Essentia-to-Metadata), [leo-io](https://github.com/leo-io/Essentia-to-Metadata), [prime-optimal](https://github.com/prime-optimal/Essentia-to-Metadata), [wjulio](https://github.com/wjulio/Essentia-to-Metadata) | Main branches matched upstream at fe6b094. |
| — | [sushicoder-101](https://github.com/sushicoder-101/Essentia-to-Metadata/commit/07ce729) | Earlier upstream history, no separate feature to port. |

### The three mood implementations

D3, E1 and F2 use the same ID3v2.4 `TMOO` frame. D carries several text values. E also attempted to store confidence in a comment but saved the label string in that field. F wrote a second copy into a comment. The shared writer uses one native frame with separate text values and puts optional scored evidence in a dedicated custom tag. No comment is added or removed.

## Seven issues addressed

| Issue | Implementation |
| --- | --- |
| Overwrite protection varies by format | A shared field planner runs before format-specific edits. Existing tags are protected by default. |
| Existing tags hide missing analyses | The cache is queried for each requested model and revision. A populated genre never suppresses a new key or mood analysis. |
| Confidence attached to unrelated retained metadata | Evidence is associated with selected output values. Preserved fields receive no new confidence, and explicit replacements update or clear the matching score field. |
| Unlimited duration fails on infinity conversion | Integer zero selects the complete stream. No infinite sample count is constructed. |
| Duplicated sequential and parallel code | Both paths invoke the same analysis function and parent-side completion logic. |
| Failed writes reported as successful | Verify the staged edit and signal errors through logs, failure records and one-shot exit status. Incomplete paths are retried. |
| Model completion cannot be compared across formats | One SQLite schema records content IDs, versions, settings, full model results, output decisions and errors. |

## Settings to review after listening

The D4 fork changed several configuration initializers. These integration settings are starting values for local evaluation. Experiment with the same cached predictions before changing the working configuration.

| Setting | D fork | Local integration | Recommendation |
| --- | --- | --- | --- |
| Minimum genre score | 10% | 15% | Compare 10% when few tracks get a genre. |
| Minimum mood/theme score | 5% | 0.5% | Compare 0.5%, 2% and 5% on familiar songs. |
| Genre layout | Child only | Parent and child in one label | Try `split` for Navidrome parent and subgenre browsing. |
| Duration | 900 s | 300 s | Try 0 for full-length mixes. Changing duration requires new analysis. |
| Replace existing fields | Enabled | Disabled | Keep disabled alongside Lidarr. |
| Confidence tags | Disabled | Disabled | Inspect SQLite scores first. |
| Maximum moods (D2) | 5 | 5 | Adjust with `--moods` or `MOODS`. |

Additional operating choices are read-only media in Compose, database-only results, one analysis worker and four scan threads. No automatic changes are made to Lidarr or Navidrome.

## Validation recorded for the initial integration

Manual checks used generated audio and video samples. All 27 built-in analyses ran on CPU with unlimited duration. The bundled TensorFlow runtime warned about an unknown MAEST graph attribute (`grad_x`) and continued with all 519 outputs. This checks execution and shapes. Accuracy and thresholds still need evaluation against familiar music.

Manual checks also covered model downloads, sample custom training, two workers, file lists, cached exports, similarity, polling and unchanged-file detection and tag edits on MP3, FLAC, MP4 and MKV. An attempted edit of a hardlinked MP3 returned a failure. The Compose configurations were parsed for both profiles. Container builds, GPU execution, live Lidarr and Navidrome behavior and real NAS access remain unverified. The automated test suite is deferred until after local evaluation.
