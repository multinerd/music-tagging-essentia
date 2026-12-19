# Model selection and tuning

Use `python src/tag_music.py --list-models` to see the local inventory. The downloader verifies SHA-256 for each graph and class metadata file against [the manifest](src/tagger/models.json). It downloads to a temporary file and replaces a cached file only after verification. Standard scans verify selected models and report any missing or mismatched pair. `--cached-only` reuses the database without running the graphs.

```bash
python src/tag_music.py --download default maest moods characteristics listening autotags mtg_jamendo_instrument mtg_jamendo_genre tempocnn
python src/tag_music.py /music --models default maest mtg_jamendo_genre --genre-format split --export json
python src/tag_music.py /music --models default moods characteristics listening mtg_jamendo_instrument autotags --key --bpm both
```

The `default` group includes the track embedding, Discogs 400 and Jamendo mood/theme. `all` includes every built-in analysis, with user-trained classifiers selected separately. Explicit `--models` replaces the default list. Dependencies such as the shared EffNet extractor are selected automatically. Use `--no-genres` or `--no-moods` to exclude a category.

## Reading the output

| Model or group | What you get | How to use it |
| --- | --- | --- |
| `genre_discogs400` | 400 Discogs style scores | Main genre field, useful for detailed subgenres |
| `maest` | 519 Discogs style scores, using 30-second patches | Compare against EffNet on ambiguous tracks. Use `--model maest` to make MAEST the only Discogs backend |
| `mtg_jamendo_genre` | 87 genre labels, including some eras and descriptors | Separate `GENRE_JAMENDO` field for a second opinion |
| `mtg_jamendo_moodtheme` | 56 possible moods and themes | Multiple values in `MOOD`. Expect use cases like Film alongside moods such as Relaxing |
| `moods` | Mood/theme plus seven independent classifiers | Compare happy, sad, aggressive, relaxed, party, acoustic and electronic scores separately. A song may score high for both happy and sad |
| `characteristics` | Danceability, vocal presence, tonal vs atonal, bright vs dark timbre, binary voice category | Filter instrumental dance music or find darker timbres. Voice category is an uncertain acoustic label. It cannot establish anyone's identity or gender. The proposed field is suppressed when voice presence is at most 50% |
| `listening` | Two-class and three-class versions of approachability and engagement | Approachability estimates broad accessibility. Engagement estimates focused vs background listening. These are predictions from sound, independent of your play history |
| `mtg_jamendo_instrument` | 40 instrument and sound-source labels | Find likely piano, guitar, strings or synthesizer tracks. Labels describe the mix and do not isolate stems |
| `autotags` | Jamendo Top 50 and MagnaTagATune, 50 labels each | Two independent lists, `TAGS_JAMENDO` and `TAGS_MTT`, mixing genre, instrumentation, texture and other attributes |
| `key` | Essentia key, scale and strength | `INITIALKEY`, for example A minor. Strength is an estimator output |
| `percival`, `tempocnn` | Classical and neural tempo estimators | `--bpm both` stores both. Select the main `BPM` with `--bpm-primary tempocnn` or `percival`. Check half-time and double-time disagreements |
| `embedding` | One mean-pooled 1,280-value Discogs EffNet vector | [Similarity search and custom classifiers](DATA.md) |

The genre and general tagging models use locally downloaded weights. Audio, titles and artist names stay local. Model training datasets supply the label vocabulary. No Jamendo, Discogs or other per-track web lookup is performed. See the [model catalog](https://essentia.upf.edu/models.html) for training details.

All classifier scores are saved before filtering. For binary and three-class models the highest score determines the proposed field. Inspect both sides of a binary result before relying on marginal decisions. A 51% party score and a 99% party score would produce the same label.

## Comparing formats and cutoffs

- `--genres 3` caps the number of selected raw genre predictions per primary, secondary Discogs or custom classifier. `--genre-threshold 15` is a percentage. If no style qualifies, no Discogs genre is proposed.
- `--moods 5 --mood-threshold 0.5` allows up to five Jamendo themes at or above 0.5%. Raise the cutoff to drop weaker suggestions.
- `--multi-label-threshold 10 --max-labels 10` controls the extra Jamendo genre and instrument models and both general taggers.
- `--genre-format split` converts `Electronic---House` to two independent values, `Electronic` and `House`. Other choices are `parent_child`, `child_parent`, `child_only` and `raw`. Duplicate values are removed case-insensitively. Splitting may produce more values than the raw prediction limit.
- When both Discogs classifiers run, EffNet fills `GENRE` and MAEST fills `GENRE_MAEST`. Custom genre predictions join the main field. Jamendo stays separate.
- Copy [config/genre_map.example.json](config/genre_map.example.json) to `MODEL_DIR/genre_map.json`, use `--genre-map /path/to/map.json` or disable with `--genre-map none`. Raw and formatted Discogs labels and custom genre labels can be renamed or hidden. In split mode the full-label alias replaces the child, and the parent can have its own alias.

Run `python src/tag_music.py /music --cached-only --genre-format split --moods 5 --mood-threshold 2 --dry-run` after a default scan to preview another threshold without running inference again. Include the original model selection and duration when comparing other runs.

## Complete genre map

[config/genre_map.example.json](config/genre_map.example.json) is optional. All 519 raw Discogs style keys come from the pinned MAEST metadata. The 400 EffNet labels form a subset. The map keeps a separate `Hip Hop` parent alias and an `Electronic---Trap` example for custom labels. The built-in Trap prediction is `Hip Hop---Trap`. The example enables every label. Put unwanted raw names such as `Non-Music---Interview` in `hide` to suppress them.

The supplied aliases are intended for `split` so that the parent stays separate. With `parent_child`, `child_parent`, `raw` and `child_only` the same alias replaces the entire value. Remove individual aliases to fall back to the chosen format. Built-in display normalization can adjust case and punctuation after mapping. Some parent categories share child names and matching values are deduplicated.

The `jamendo_reference` object records all 87 labels from the pinned Jamendo genre model and their normal display values. `GENRE_JAMENDO` follows a separate classification path that ignores this map. General audio taggers have their own fields. Add labels from locally trained classifiers to `aliases` as needed.

For Compose with the default model mount, copy the example once and set `GENRE_FORMAT=split` in `.env`.

```bash
mkdir -p models
cp -n config/genre_map.example.json models/genre_map.json
```

## Train your own genres

Create a separate training directory with one subdirectory per genre, for example `/training/Afrobeats`, `/training/Afro House` and `/training/Other`. Each genre needs positive and negative examples. Use `Other` for unrelated material. Identical encoded audio in multiple genre folders is treated as one track with multiple labels. Curate a varied sample, and reserve unfamiliar artists for a separate listening review.

```bash
python src/tag_music.py --download embedding
python src/train_custom_genres.py /training --max-per-genre 200 --val-fraction 0.2
python src/tag_music.py /music --models custom --custom-threshold 50 --export json
```

For Docker, mount the training folder separately and use the same model and data volumes.

```bash
docker compose --project-directory . -f docker/docker-compose.yml run --rm -v /path/to/training:/training:ro essentia-tagger train /training
docker compose --project-directory . -f docker/docker-compose.yml run --rm essentia-tagger scan --models default custom --custom-threshold 50
```

The trainer fits independent balanced logistic classifiers using cached EffNet vectors. It groups identical audio before selecting validation tracks and estimates normalization from training tracks only. Validation counts show true positives, predicted positives and actual positives at 50%. Small datasets may leave no valid holdout. The validation split does not group different recordings by artist.

The default output pair is `custom_genres.npz` and `custom_genres.json` in the model directory. Choose your own prefix with `--output` and pass the same prefix to `--custom-model`. Back up an existing pair before retraining. Match training and inference `--max-duration`. The native CLI automatically detects the default pair when no explicit model list is supplied. Compose sets `MODELS` explicitly, so include `custom` there to enable it. Use `--custom-only` to exclude other genre models while retaining selected non-genre analyses.
