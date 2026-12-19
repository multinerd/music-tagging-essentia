#!/usr/bin/env python3
"""Analyze local media, cache the results, and optionally write selected metadata."""

import os

# Limit TF threading per worker to avoid oversubscription.
# Essentia imports are deferred until after the thread settings are configured.
for key, value in (
    ("TF_CPP_MIN_LOG_LEVEL", "2"),
    ("TF_NUM_INTEROP_THREADS", "1"),
    ("TF_NUM_INTRAOP_THREADS", "2"),
    ("OMP_NUM_THREADS", "1"),
    ("OPENBLAS_NUM_THREADS", "1"),
):
    os.environ.setdefault(key, value)

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from tagger import catalog, engine, scan
from tagger.classify import genre_map
from tagger.store import Store

logger = logging.getLogger(__name__)


def parser():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    p.add_argument(
        "paths", nargs="*", type=Path, help="Files or library directories, before --models"
    )
    p.add_argument("--auto", "-a", action="store_true", help="Unattended mode")
    p.add_argument("--single-file", "-f", action="store_true")
    p.add_argument("--file-list", type=Path, help="NUL-delimited path list, or one path per line")
    p.add_argument("--library", type=Path, help="Save a default directory for the folder browser")
    p.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.getenv("DATA_DIR", "~/.local/share/essentia-tagger")),
    )
    p.add_argument("--model-dir", type=Path, default=catalog.MODEL_DIR)
    p.add_argument("--log-dir", type=Path)
    p.add_argument("--quiet", "-q", action="store_true")
    p.add_argument("--list-models", action="store_true")
    p.add_argument(
        "--download",
        nargs="*",
        metavar="MODEL",
        help="Download selected model groups and exit. Empty means default.",
    )
    p.add_argument(
        "--models", nargs="+", metavar="ID", help="Exact model list or groups, see --list-models"
    )
    p.add_argument("--model", "-m", choices=["effnet", "maest"], help="Primary Discogs backend")
    p.add_argument("--no-genres", action="store_true")
    p.add_argument("--no-moods", action="store_true")
    p.add_argument("--key", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--bpm", choices=["percival", "tempocnn", "both", "none"])
    p.add_argument("--no-bpm", dest="bpm", action="store_const", const="none")
    p.add_argument("--bpm-primary", choices=["percival", "tempocnn"], default="tempocnn")
    p.add_argument("--maest-duration", type=int, default=0, help="Centered MAEST sample in seconds; 0 uses the full analysis signal")
    p.add_argument("--max-duration", type=int, default=300, help="Seconds per track, 0 for all")
    p.add_argument(
        "--workers",
        "-w",
        type=int,
        default=int(os.getenv("WORKERS", "1")),
        help="Analysis processes, 0 selects automatically",
    )
    p.add_argument("--genres", "-g", type=int, default=3)
    p.add_argument("--moods", type=int, default=5)
    p.add_argument("--max-labels", type=int, default=10)
    p.add_argument("--genre-threshold", "-gt", type=float, default=15)
    p.add_argument("--mood-threshold", "-mt", type=float, default=0.5)
    p.add_argument("--multi-label-threshold", type=float, default=10)
    p.add_argument(
        "--genre-format",
        "-gf",
        choices=["split", "parent_child", "child_parent", "child_only", "raw"],
        default="parent_child",
    )
    p.add_argument("--genre-map", help="JSON mapping path or none")
    p.add_argument("--custom-model", help="Training output prefix or none")
    p.add_argument("--custom-only", action="store_true")
    p.add_argument("--custom-threshold", type=float, default=50)
    p.add_argument(
        "--write",
        choices=["none", "missing", "custom"],
        default=os.getenv("WRITE_MODE", "none"),
        help="Database only, fill missing tags once, or fill ESSENTIA_PREDICTED_* tags once",
    )
    p.add_argument(
        "--fields", nargs="+", help="Limit writes by logical name, e.g. MOOD INITIALKEY BPM"
    )
    p.add_argument(
        "--confidence-tags",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Separate custom fields for predictions actually written",
    )
    p.add_argument(
        "--overwrite",
        "-o",
        action="store_true",
        help="One-shot replacement of targeted fields. Requires --write missing or custom.",
    )
    p.add_argument(
        "--reapply",
        action="store_true",
        help="Revisit previously handled fields, preserving populated values",
    )
    p.add_argument(
        "--dry-run",
        "-d",
        action="store_true",
        help="Preview without persisting predictions, exports or tag edits",
    )
    p.add_argument("--refresh-models", nargs="+", help="Recompute only named selected models")
    p.add_argument("--force", action="store_true", help="Recompute requested predictions once")
    p.add_argument(
        "--verify-audio", action="store_true", help="Rehash even if file attributes match"
    )
    p.add_argument(
        "--cached-only",
        action="store_true",
        help="Fail on missing cached results instead of invoking ML",
    )
    p.add_argument("--export", nargs="+", choices=["json", "txt", "npy"])
    p.add_argument("--export-dir", type=Path)
    p.add_argument("--embedding-out", type=Path, help="Exact .npy path for a single file")
    p.add_argument("--similar", type=Path, help="Rank stored embeddings by cosine similarity")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--watch", choices=["poll", "inotify"])
    p.add_argument("--poll-interval", type=int, default=int(os.getenv("POLL_INTERVAL", "300")))
    p.add_argument("--settle", type=int, default=int(os.getenv("SETTLE_SECONDS", "20")))
    p.add_argument("--scan-jobs", type=int, default=int(os.getenv("SCAN_JOBS", "4")))
    return p


def choose(cfg):
    models = catalog.expand(cfg.models or catalog.BASE)
    # Selectable genre model backends.
    # - effnet: Discogs-EffNet embeddings + Discogs-400 classification head.
    # - maest: MAEST-30s transformer trained on the Discogs23 dataset (519 styles).
    if cfg.model:
        models = [m for m in models if m not in ("maest", "genre_discogs400")]
        models.append("maest" if cfg.model == "maest" else "genre_discogs400")
    # Custom genre model: explicit path, or auto-detect at the default location
    custom = cfg.custom_model
    prefix = cfg.model_dir / "custom_genres"
    if custom and custom != "none":
        prefix = Path(custom.removesuffix(".json").removesuffix(".npz")).expanduser().resolve()
        models.append("custom")
    elif custom != "none" and not cfg.models and Path(str(prefix) + ".npz").exists():
        models.append("custom")
    if cfg.custom_only:
        if cfg.no_genres or custom == "none":
            raise ValueError("Conflicting custom genre options")
        models = [
            m for m in models if m not in ("genre_discogs400", "maest", "mtg_jamendo_genre")
        ] + ["custom"]
    if cfg.no_genres:
        models = [
            m
            for m in models
            if m not in ("genre_discogs400", "maest", "mtg_jamendo_genre", "custom")
        ]
    if cfg.no_moods:
        models = [m for m in models if m not in catalog.GROUPS["moods"]]
    if cfg.key is not None:
        models = [m for m in models if m != "key"] + (["key"] if cfg.key else [])
    if cfg.bpm:
        models = [m for m in models if m not in ("tempocnn", "percival")]
        if cfg.bpm != "none":
            models += ["tempocnn", "percival"] if cfg.bpm == "both" else [cfg.bpm]
    if cfg.embedding_out or "npy" in (cfg.export or []):
        models.append("embedding")
    if not models:
        raise ValueError("Select at least one analysis")
    if "custom" in models and custom == "none":
        raise ValueError("Custom classifier explicitly disabled")
    cfg.custom_model = prefix if "custom" in models else None
    cfg.selected = catalog.expand(models)
    cfg.primary = "genre_discogs400" if "genre_discogs400" in models else "maest"
    if cfg.bpm_primary not in models:
        cfg.bpm_primary = "tempocnn" if "tempocnn" in models else "percival"
    # Each MAEST worker loads its own copy. Keep the automatic default low.
    if not cfg.workers:
        cfg.workers = min(2 if "maest" in models else 4, max(1, (os.cpu_count() or 2) // 2))
    # Genre alias/hide map: explicit file, or auto-detect at the default location
    default_map = cfg.model_dir / "genre_map.json"
    path = (
        None
        if cfg.genre_map == "none"
        else (
            Path(cfg.genre_map).expanduser()
            if cfg.genre_map
            else default_map
            if default_map.exists()
            else None
        )
    )
    cfg.mapping = genre_map(path)


def paths(cfg):
    paths = list(cfg.paths)
    # Persistent settings file for storing the default library path
    bookmark = cfg.data_dir / "library.txt"
    if cfg.library:
        lib = cfg.library.expanduser().resolve()
        if not lib.is_dir():
            raise ValueError("Missing library directory")
        if cfg.data_dir.is_relative_to(lib):
            raise ValueError("Keep the data directory outside your library")
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        bookmark.write_text(str(lib))
        if not paths:
            paths.append(lib)
    if cfg.file_list:
        raw = cfg.file_list.expanduser().read_bytes()
        paths.extend(
            Path(os.fsdecode(item))
            for item in (raw.split(b"\0") if b"\0" in raw else raw.splitlines())
            if item
        )
    if not paths and not cfg.auto and not cfg.file_list and sys.stdin.isatty():
        from tagger.browser import browse_directory

        start = bookmark.read_text() if bookmark.exists() else str(Path.cwd())
        choice = input(f"Library path [{start}] or b to browse: ").strip()
        paths = (
            [Path(s) for s in (browse_directory(start) or [])]
            if choice == "b"
            else [Path(choice or start)]
        )
        if not paths:
            raise ValueError("No selection")
        print("Groups:", ", ".join(catalog.GROUPS))
        cfg.models = input("Models or groups [default]: ").split() or None
        cfg.write = input("Write mode (none, missing, custom) [none]: ").strip() or "none"
        cfg.dry_run = input("Preview only? [Y/n] ").lower() != "n"
    if not paths:
        raise ValueError("Specify a path or a nonempty --file-list")
    roots = [p.expanduser().absolute() for p in paths]
    if (cfg.single_file or cfg.embedding_out) and (len(roots) != 1 or not roots[0].is_file()):
        raise ValueError("Expected a single existing file")
    for root in roots:
        if root.is_symlink():
            raise ValueError(f"Use the original path instead of a symlink: {root}")
        if cfg.watch and not root.is_dir():
            raise ValueError("Watch mode requires directories")
        source = root.resolve() if root.is_dir() else root.resolve().parent
        for output in [
            cfg.data_dir,
            cfg.log_dir,
            cfg.export_dir if cfg.export else None,
            cfg.embedding_out,
        ]:
            if output and output.resolve().is_relative_to(source):
                raise ValueError(
                    f"Keep data, logs and exports outside the music directory: {output}"
                )
    return [p.resolve() for p in roots]


def main():
    cfg = parser().parse_args()
    cfg.model_dir = cfg.model_dir.expanduser().resolve()
    cfg.data_dir = cfg.data_dir.expanduser().resolve()
    cfg.log_dir = (cfg.log_dir or cfg.data_dir / "logs").expanduser().resolve()
    cfg.export_dir = (cfg.export_dir or cfg.data_dir / "exports").expanduser().resolve()
    if cfg.list_models:
        for name in catalog.REGISTRY:
            installed = all(
                catalog.path_for(cfg.model_dir, name, s).is_file() for s in ("pb", "json")
            )
            print(f"{name:28} {'present' if installed else 'missing'}")
        print("Built-in: key, percival. User trained: custom")
        for name, items in catalog.GROUPS.items():
            print(f"{name}: {', '.join(items)}")
        return 0
    if cfg.download is not None:
        selected = catalog.expand(cfg.download or catalog.BASE)
        if "custom" in selected:
            raise ValueError("Use train_custom_genres.py to make a custom model")
        catalog.ensure(cfg.model_dir, selected, download=True)
        print(f"Verified models in {cfg.model_dir}")
        return 0
    if cfg.limit < 1:
        raise ValueError("Choose a positive similarity limit")
    if cfg.similar:
        store = Store(cfg.data_dir / "analysis.sqlite3")
        try:
            rev = engine.revisions(["embedding"], cfg.max_duration, None)["embedding"]
            for score, path in store.similar(cfg.similar.expanduser().resolve(), rev, cfg.limit):
                print(f"{score:.6f}\t{path}")
        finally:
            store.close()
        return 0
    if cfg.embedding_out:
        cfg.embedding_out = cfg.embedding_out.expanduser().resolve()
        if cfg.embedding_out.suffix != ".npy":
            raise ValueError("--embedding-out requires a .npy destination")
    roots = paths(cfg)
    choose(cfg)
    if cfg.write not in ("none", "missing", "custom"):
        raise ValueError("Invalid write mode")
    if cfg.write == "none" and (cfg.overwrite or cfg.reapply):
        raise ValueError("Specify a --write mode before changing fields")
    if cfg.watch and (cfg.refresh_models or cfg.force or cfg.reapply or cfg.overwrite or cfg.dry_run or cfg.verify_audio):
        raise ValueError(
            "Use force, reapply, overwrite, dry-run and verification only in one-shot scans"
        )
    if (cfg.force or cfg.refresh_models) and cfg.cached_only:
        raise ValueError("--force conflicts with --cached-only")
    if cfg.refresh_models and not set(cfg.refresh_models).issubset(cfg.selected):
        raise ValueError("Refresh models must be selected analyses")
    if cfg.fields:
        cfg.fields = [s.upper() for s in cfg.fields]
    if (
        min(cfg.workers, cfg.scan_jobs, cfg.genres, cfg.moods, cfg.max_labels, cfg.poll_interval)
        < 1
        or min(cfg.settle, cfg.max_duration, cfg.maest_duration) < 0
    ):
        raise ValueError("Limits must be positive. Duration and settle can also be zero.")
    if any(
        not 0 <= t <= 100
        for t in [
            cfg.mood_threshold,
            cfg.genre_threshold,
            cfg.custom_threshold,
            cfg.multi_label_threshold,
        ]
    ):
        raise ValueError("Thresholds must be percentages from 0 to 100")
    # Fail fast with a clear message if a selected model is missing.
    if not cfg.cached_only:
        catalog.ensure(cfg.model_dir, cfg.selected)
    # Set up log file
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING if cfg.quiet else logging.INFO)
    logfile = RotatingFileHandler(
        cfg.log_dir / "tagger.log", maxBytes=10_000_000, backupCount=4, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[console, logfile],
    )
    logger.info(
        "Models %s | workers %s | write %s | state %s",
        ", ".join(cfg.selected),
        cfg.workers,
        cfg.write,
        cfg.data_dir,
    )
    return scan.run(cfg, roots)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:  # noqa: BLE001 - surface CLI errors with nonzero status
        logger.error("%s: %s", type(exc).__name__, exc)
        sys.exit(1)
