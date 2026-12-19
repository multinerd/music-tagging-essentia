"""Bounded discovery and inference. Only the parent commits results or edits files."""

import json
import fcntl
import logging
import multiprocessing
import os
import subprocess
import tempfile
import time
from collections import deque
from concurrent.futures import (
    FIRST_COMPLETED,
    ProcessPoolExecutor,
    ThreadPoolExecutor,
    wait,
)
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import numpy as np

from . import audio, engine, tags
from .catalog import AUDIO_EXTENSIONS
from .classify import classify, bpm_diagnostics
from .store import Store

logger = logging.getLogger(__name__)


def list_dir(path):
    folders, files = [], []
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name == "@eaDir" or entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False):
                folders.append(Path(entry.path))
            elif Path(entry.name).suffix.lower() in AUDIO_EXTENSIONS and entry.is_file(
                follow_symlinks=False
            ):
                files.append(Path(entry.path))
    return folders, files


def discover(roots, jobs):
    pending = deque(roots)
    visited = set()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {}
        while pending or futures:
            while pending and len(futures) < jobs:
                path = pending.popleft()
                if path in visited:
                    continue
                visited.add(path)
                if path.is_symlink():
                    yield path, "Input is a symbolic link"
                elif path.is_dir():
                    futures[pool.submit(list_dir, path)] = path
                elif path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS:
                    yield path, None
                else:
                    yield path, "Missing path or unsupported input"
            if not futures:
                continue
            for task in wait(futures, return_when=FIRST_COMPLETED).done:
                folder = futures.pop(task)
                try:
                    dirs, files = task.result()
                    pending.extend(dirs)
                    for file in files:
                        if file not in visited:
                            visited.add(file)
                            yield file, None
                except OSError as exc:
                    yield folder, str(exc)


def export_results(cfg, path, aid, revs, data, vector, fields, evidence):
    if cfg.dry_run:
        return
    folder = cfg.export_dir

    def write(dest, payload):
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            with temp.open("wb") as f:
                if isinstance(payload, bytes):
                    f.write(payload)
                else:
                    np.save(f, payload, allow_pickle=False)
            temp.replace(dest)
        finally:
            temp.unlink(missing_ok=True)

    if cfg.export:
        stem = folder / engine.fingerprint(str(path))[:24]
        if "json" in cfg.export:
            doc = {
                "path": str(path),
                "audio_id": aid,
                "seconds": cfg.max_duration,
                "maest_duration": cfg.maest_duration,
                "bpm_diagnostics": bpm_diagnostics(data),
                "models": revs,
                "predictions": data,
                "proposed": fields,
                "evidence": evidence,
            }
            write(stem.with_suffix(".json"), json.dumps(doc, indent=2, ensure_ascii=False).encode())
        if "txt" in cfg.export:
            lines = [str(path), aid]
            if bpm_diagnostics(data):
                lines.append("BPM diagnostics: " + json.dumps(bpm_diagnostics(data)))
            for name, results in data.items():
                lines.append(f"\n[{name}]  {revs[name]}")
                items = list(results.items())
                if all(isinstance(v, float) for _, v in items):
                    items.sort(key=lambda x: -x[1])
                lines.extend(f"{k}\t{v}" for k, v in items)
            write(stem.with_suffix(".txt"), "\n".join(lines).encode())
        if "npy" in cfg.export:
            write(stem.with_suffix(".npy"), np.frombuffer(vector, dtype="<f4"))
    if cfg.embedding_out:
        write(cfg.embedding_out, np.frombuffer(vector, dtype="<f4"))


def timed_analyze(*args):
    start = time.monotonic()
    return (*engine.analyze(*args), time.monotonic() - start)


def run_once(cfg, store, pool, revs, policy, roots):
    totals = {
        "found": 0,
        "unchanged": 0,
        "waiting": 0,
        "cached": 0,
        "analyzed": 0,
        "written": 0,
        "failed": 0,
    }
    jobs = {}
    started = time.monotonic()
    discovered = list(discover(roots, cfg.scan_jobs))
    total = sum(issue is None for _, issue in discovered)
    logger.info("Discovered %d audio files", total)

    full_times = []
    partial_times = []
    partial_count = 0

    def progress():
        done = totals["analyzed"] + totals["cached"] + totals["unchanged"] + totals["waiting"] + file_failures
        elapsed = time.monotonic() - started
        remaining = max(0, total - done)
        eta = (sum(full_times) / len(full_times) * remaining / cfg.workers) if full_times else None
        eta_text = "0s" if not remaining else (f"{eta:.1f}s (assuming uncached remaining)" if eta is not None else "pending full-track timing")
        logger.info("Progress %d/%d (%.1f%%) | cached=%d | full=%d | partial=%d | failed=%d | elapsed %.1fs | ETA %s", done, total, 100 * done / max(1, total), totals["cached"], totals["analyzed"] - partial_count, partial_count, file_failures, elapsed, eta_text)

    file_failures = 0

    def failure(path, exc):
        totals["failed"] += 1
        logger.error("%s | %s", path, exc)
        if not cfg.dry_run:
            store.failed(path, exc)

    def complete(context, outcome):
        nonlocal partial_count
        path, sig, aid, data, missing = context
        new, vector, errors, duration = outcome
        if audio.signature(path) != sig:
            raise ValueError("File changed while processing. Retry after it settles.")
        data.update(new)
        if not cfg.dry_run:
            store.save(path, sig, aid, revs, new, vector)
        if errors:
            raise RuntimeError(json.dumps(errors))
        fields, evidence = classify(data, cfg)
        handled = store.handled(path, aid)
        # Write tags in main process (safe, sequential I/O)
        changes, actions = tags.apply(path, sig, aid, fields, evidence, handled, cfg)
        if changes and not cfg.dry_run:
            totals["written"] += 1
            sig = audio.signature(path)
        export_results(cfg, path, aid, revs, data, vector, fields, evidence)
        if not cfg.dry_run:
            store.finish(path, sig, aid, policy, actions)
        if new:
            if len(missing) == len(revs):
                full_times.append(duration)
            else:
                partial_count += 1
                partial_times.append(duration)
        totals["analyzed" if new else "cached"] += 1
        progress()
        logger.info(
            "%s | %s | %s | %s=%s",
            path,
            ("ran " + ",".join(new)) if new else "cached",
            json.dumps(fields, ensure_ascii=False),
            "would write" if cfg.dry_run else "wrote",
            ", ".join(changes) or "nothing",
        )

    def drain():
        nonlocal file_failures
        for future in wait(jobs, return_when=FIRST_COMPLETED).done:
            context = jobs.pop(future)
            try:
                complete(context, future.result())
            except Exception as exc:
                file_failures += 1
                failure(context[0], exc)
                progress()
                if isinstance(exc, BrokenProcessPool):
                    raise

    for path, issue in discovered:
        if issue:
            failure(path, issue)
            continue
        totals["found"] += 1
        try:
            sig = audio.signature(path)
            previous = store.current(path)
            same = previous and previous[0] == sig
            if cfg.watch and same and previous[2] == policy:
                totals["unchanged"] += 1
                progress()
                continue
            if cfg.watch and not store.stable(path, sig, cfg.settle):
                totals["waiting"] += 1
                progress()
                continue
            aid = previous[1] if same and not cfg.verify_audio else audio.audio_id(path)
            data, pooled = store.lookup(aid, revs)
            missing = [name for name in revs if name not in data or cfg.force or name in (cfg.refresh_models or [])]
            context = (path, sig, aid, data, missing)
            if not missing:
                complete(context, ({}, pooled, {}, 0))
                continue
            if cfg.cached_only:
                raise ValueError("Uncached models: " + ", ".join(missing))
            args = (path, missing, cfg.model_dir, cfg.max_duration, cfg.custom_model, pooled, cfg.maest_duration)
            if pool is None:
                complete(context, timed_analyze(*args))
            else:
                jobs[pool.submit(timed_analyze, *args)] = context
                if len(jobs) >= cfg.workers * 2:
                    drain()
        except Exception as exc:
            file_failures += 1
            failure(path, exc)
            progress()
            if isinstance(exc, BrokenProcessPool):
                raise
    while jobs:
        drain()
    report = logger.warning if totals["failed"] else logger.info
    report(" ".join(f"{key}={count}" for key, count in totals.items()))
    return totals


def run(cfg, roots):
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    with (cfg.data_dir / "scan.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another scan or watcher is using this data directory") from exc
        return run_locked(cfg, roots)


def run_locked(cfg, roots):
    revs = engine.revisions(cfg.selected, cfg.max_duration, cfg.custom_model, cfg.maest_duration)
    policy = engine.fingerprint(
        [
            "metadata-v3",
            revs,
            cfg.write,
            cfg.confidence_tags,
            cfg.fields,
            cfg.genre_format,
            cfg.genres,
            cfg.moods,
            cfg.genre_threshold,
            cfg.mood_threshold,
            cfg.multi_label_threshold,
            cfg.custom_threshold,
            cfg.max_labels,
            cfg.mapping[0],
            sorted(cfg.mapping[1]),
            cfg.export,
            str(cfg.export_dir),
            cfg.primary,
            cfg.bpm_primary,
        ]
    )
    store = Store(cfg.data_dir / "analysis.sqlite3")
    pool = None
    try:
        if not cfg.dry_run:
            store.record_models(revs, cfg.max_duration, cfg.custom_model, cfg.maest_duration)
        if cfg.workers > 1 and not cfg.cached_only:
            pool = ProcessPoolExecutor(cfg.workers, mp_context=multiprocessing.get_context("spawn"))
        while True:
            counts = run_once(cfg, store, pool, revs, policy, roots)
            if not cfg.watch:
                return 1 if counts["failed"] else 0
            delay = (
                min(cfg.poll_interval, cfg.settle or 1) if counts["waiting"] else cfg.poll_interval
            )
            if cfg.watch == "poll":
                time.sleep(delay)
            else:
                # Timeout also reconciles missed events, processing failures and restarts.
                result = subprocess.run(
                    [
                        "inotifywait",
                        "-q",
                        "-r",
                        "-t",
                        str(delay),
                        "-e",
                        "close_write,moved_to,create,delete,attrib",
                        *map(str, roots),
                    ],
                    check=False,
                    stdout=subprocess.DEVNULL,
                )
                if result.returncode not in (0, 2):
                    raise RuntimeError(
                        "inotifywait failed. Check watch limits or select --watch poll."
                    )
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
        store.close()
