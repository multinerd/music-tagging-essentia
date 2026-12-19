#!/usr/bin/env python3
"""Train a multi-label classifier on cached track-level EffNet features."""

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from tagger import audio, catalog, engine
from tagger.classify import BACKGROUND
from tagger.store import Store


def fit(x, y, iterations, l2):
    # One independent logistic classifier per label, with per-class balancing.
    weights = np.zeros((x.shape[1], y.shape[1]), dtype=np.float32)
    bias = np.zeros(y.shape[1], dtype=np.float32)
    positives = y.mean(axis=0)
    scale = np.where(y > 0, 0.5 / positives, 0.5 / (1 - positives))
    rate = 1.0 / (0.25 * np.linalg.norm(x, ord="fro") ** 2 * scale.max() / len(y) + l2 + 1)
    for _ in range(iterations):
        prediction = 1 / (1 + np.exp(-np.clip(x @ weights + bias, -60, 60)))
        delta = (prediction - y) * scale
        weights -= rate * (x.T @ delta / len(x) + l2 * weights)
        bias -= rate * delta.mean(axis=0)
    return weights, bias


def split(y, fraction, seed):
    # No identical audio appears in both sets. Keep positives and negatives
    # for every class on the training side, even for small overlapping sets.
    train = np.ones(len(y), dtype=bool)
    remaining = round(fraction * len(y))
    counts = y.sum(axis=0)
    n = len(y)
    for i in np.random.default_rng(seed).permutation(n):
        if remaining <= 0:
            break
        after = counts - y[i]
        if (after > 0).all() and (after < n - 1).all():
            counts = after
            train[i] = False
            remaining -= 1
            n -= 1
    return train


def training_data(args, store):
    records = {}
    assigned = defaultdict(set)
    revs = engine.revisions(["embedding"], args.max_duration, None)
    store.record_models(revs, args.max_duration, None)
    rng = np.random.default_rng(args.seed)
    root = args.training_dir.expanduser().resolve()
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        paths = sorted(
            p
            for p in folder.rglob("*")
            if p.is_file() and p.suffix.lower() in catalog.AUDIO_EXTENSIONS
        )
        rng.shuffle(paths)
        for path in paths[: args.max_per_genre]:
            sig = audio.signature(path)
            aid = audio.audio_id(path)
            if aid not in records:
                _, vector = store.lookup(aid, revs)
                if vector is None:
                    fresh, vector, errors = engine.analyze(
                        path, ["embedding"], args.model_dir, args.max_duration, None
                    )
                    if errors or vector is None:
                        raise ValueError(f"{path}: {errors}")
                    if sig != audio.signature(path):
                        raise ValueError(f"{path} changed during training")
                    # Keep training paths out of the similarity search view.
                    store.cache_only(aid, revs, fresh, vector)
                records[aid] = np.frombuffer(vector, dtype="<f4")
            if folder.name.casefold() not in BACKGROUND:
                assigned[aid].add(folder.name)
        print(f"{folder.name}: {min(len(paths), args.max_per_genre)} inputs", flush=True)
    classes = sorted(set().union(*assigned.values()))
    if not records or not classes:
        raise ValueError("Expected a folder per genre and optional Other/ negatives")
    x = np.stack(list(records.values()))
    y = np.array([[c in assigned[key] for c in classes] for key in records], dtype=np.float32)
    if (y.sum(axis=0) == len(y)).any():
        raise ValueError("Every genre needs negative examples. Add unrelated tracks under Other/.")
    return x, y, classes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("training_dir", type=Path)
    p.add_argument("--output", "-o", type=Path)
    p.add_argument("--model-dir", type=Path, default=catalog.MODEL_DIR)
    p.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.getenv("DATA_DIR", "~/.local/share/essentia-tagger")),
    )
    p.add_argument("--max-duration", type=int, default=300)
    p.add_argument("--max-per-genre", type=int, default=200)
    p.add_argument("--val-fraction", type=float, default=0.2)
    p.add_argument("--iters", type=int, default=500)
    p.add_argument("--l2", type=float, default=0.001)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()
    if (
        args.max_duration < 0
        or min(args.max_per_genre, args.iters) < 1
        or not 0 <= args.val_fraction < 1
        or args.l2 < 0
    ):
        p.error("Invalid training limits")
    args.model_dir = args.model_dir.expanduser().resolve()
    output = (args.output or args.model_dir / "custom_genres").expanduser().resolve()
    root = args.training_dir.expanduser().resolve()
    if output.is_relative_to(root) or args.data_dir.expanduser().resolve().is_relative_to(root):
        p.error("Keep the training outputs and database outside the training directory")
    catalog.ensure(args.model_dir, ["embedding"])
    store = Store(args.data_dir.expanduser() / "analysis.sqlite3")
    try:
        # Extract features
        x, y, classes = training_data(args, store)
    finally:
        store.close()
    # Split by track (all labels for the same audio stay on the same side)
    train = split(y, args.val_fraction, args.seed)
    mean = x[train].mean(axis=0)
    std = x[train].std(axis=0)
    std[std < 1e-6] = 1
    z = (x - mean) / std
    # Train
    weights, bias = fit(z[train], y[train], args.iters, args.l2)
    metrics = {}
    if (~train).any():
        preds = z[~train] @ weights + bias >= 0
        actual = y[~train] > 0
        for i, label in enumerate(classes):
            tp = int(np.sum(preds[:, i] & actual[:, i]))
            metrics[label] = {
                "true_positive": tp,
                "predicted": int(preds[:, i].sum()),
                "actual": int(actual[:, i].sum()),
            }
            print(label, metrics[label])
    else:
        print("No separate validation tracks available")
    meta = {
        "name": output.name,
        "classes": classes,
        "activation": "sigmoid",
        "embedding_sha256": catalog.REGISTRY["embedding"]["pb"],
        "max_duration": args.max_duration,
        "trained": datetime.now(timezone.utc).isoformat(),
        "train_tracks": int(train.sum()),
        "validation_tracks": int((~train).sum()),
        "validation": metrics,
    }
    # Save
    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez(str(output) + ".npz", W=weights, b=bias, feat_mean=mean, feat_std=std)
    Path(str(output) + ".json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Saved model pair at {output}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - surface CLI errors with nonzero status
        sys.exit(str(exc))
