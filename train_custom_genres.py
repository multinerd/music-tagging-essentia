#!/usr/bin/env python3
"""
Train a custom genre model on YOUR OWN music for genres the built-in models
don't know — Amapiano, Gqom, Afro House, Phonk, Jersey Club, or any personal
Rekordbox crate vocabulary.

How it works
------------
No published Essentia/MTG model covers many newer scene genres, so this script
lets you teach the tagger from your own labeled tracks. It reuses the same
Discogs-EffNet embedding model the tagger already runs: each training track is
converted into an embedding vector, then a small softmax classifier is trained
on top (transfer learning — exactly how MTG builds its own classification
heads). Training runs on CPU in seconds once embeddings are extracted.

Training data layout — one folder per genre, 20+ tracks each (more is better):

    training/
    ├── Amapiano/         <- folder name = genre tag that will be written
    │   ├── track1.mp3
    │   └── ...
    ├── Gqom/
    ├── Afro House/
    └── Other/            <- recommended: a mix of tracks from the REST of
                             your library. "Other" is never written as a tag;
                             it teaches the model when to stay quiet.

Usage:
    python train_custom_genres.py /path/to/training
    python train_custom_genres.py /path/to/training --output ~/essentia_models/custom_genres

Then tag with:
    python tag_music.py /path/to/music --auto            # auto-detected
    python tag_music.py /path/to/music --auto --custom-model ~/essentia_models/custom_genres
"""
import os
import sys
import json
import argparse
from datetime import datetime
from pathlib import Path

import numpy as np

from tag_music import (
    AUDIO_EXTENSIONS,
    CUSTOM_IGNORE_CLASSES,
    CUSTOM_MODEL_DEFAULT_PREFIX,
    EMBEDDING_MODEL_FILE,
    MODEL_DIR,
    model_path,
)

EMBEDDING_DIM_NOTE = "Discogs-EffNet embeddings (same model the tagger uses)"


def find_training_classes(root):
    """Map class name -> list of audio files, from one folder per genre"""
    root = Path(root)
    classes = {}
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.name.startswith('.'):
            continue
        files = sorted(
            f for f in entry.rglob('*')
            if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
        )
        if files:
            classes[entry.name] = files
    return classes


def extract_track_features(embedding_model, filepath, max_duration, segments):
    """Extract mean-pooled embedding vectors for one track.

    The track is split into `segments` equal chunks of embedding frames and
    each chunk is mean-pooled, giving several training samples per track —
    a cheap augmentation that helps a lot with small crates.
    """
    from essentia.standard import MonoLoader

    audio = MonoLoader(filename=str(filepath), sampleRate=16000, resampleQuality=1)()
    max_samples = int(max_duration * 16000)
    if max_samples and len(audio) > max_samples:
        audio = audio[:max_samples]

    emb = np.asarray(embedding_model(audio), dtype=np.float32)
    emb = emb.reshape(-1, emb.shape[-1])
    if emb.shape[0] == 0:
        return []

    if emb.shape[0] < segments * 2:
        return [emb.mean(axis=0)]
    chunks = np.array_split(emb, segments, axis=0)
    return [c.mean(axis=0) for c in chunks]


def stratified_split(y, val_fraction, seed):
    """Return boolean mask: True = validation sample"""
    rng = np.random.default_rng(seed)
    val_mask = np.zeros(len(y), dtype=bool)
    for cls in np.unique(y):
        idx = np.where(y == cls)[0]
        rng.shuffle(idx)
        n_val = int(round(len(idx) * val_fraction))
        if len(idx) >= 5:
            n_val = max(1, n_val)
        val_mask[idx[:n_val]] = True
    return val_mask


def train_softmax_regression(X, y, n_classes, l2=1e-3, lr=0.05, iters=500, seed=0):
    """Multinomial logistic regression with Adam, plain numpy"""
    rng = np.random.default_rng(seed)
    n, d = X.shape
    W = rng.normal(0, 0.01, size=(d, n_classes)).astype(np.float32)
    b = np.zeros(n_classes, dtype=np.float32)
    Y = np.eye(n_classes, dtype=np.float32)[y]

    mW = np.zeros_like(W); vW = np.zeros_like(W)
    mb = np.zeros_like(b); vb = np.zeros_like(b)
    beta1, beta2, eps = 0.9, 0.999, 1e-8

    for t in range(1, iters + 1):
        z = X @ W + b
        z -= z.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)

        gz = (p - Y) / n
        gW = X.T @ gz + l2 * W
        gb = gz.sum(axis=0)

        mW = beta1 * mW + (1 - beta1) * gW
        vW = beta2 * vW + (1 - beta2) * gW * gW
        mb = beta1 * mb + (1 - beta1) * gb
        vb = beta2 * vb + (1 - beta2) * gb * gb
        c1 = 1 - beta1 ** t
        c2 = 1 - beta2 ** t
        W -= lr * (mW / c1) / (np.sqrt(vW / c2) + eps)
        b -= lr * (mb / c1) / (np.sqrt(vb / c2) + eps)

    return W, b


def predict(X, W, b):
    z = X @ W + b
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    return p


def main():
    parser = argparse.ArgumentParser(
        description='Train a custom genre model from folders of your own tracks',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Example:
  python train_custom_genres.py ~/training \\
      --output ~/essentia_models/custom_genres

Training folder layout (folder name = genre tag; 'Other' = background class):
  ~/training/Amapiano/*.mp3
  ~/training/Gqom/*.flac
  ~/training/Afro House/*.mp3
  ~/training/Other/*.mp3
"""
    )
    parser.add_argument('training_dir', help='Directory with one sub-folder per genre')
    parser.add_argument('--output', '-o', default=None, metavar='PREFIX',
                        help=f'Output path prefix for <prefix>.json/<prefix>.npz '
                             f'(default: <model-dir>/{CUSTOM_MODEL_DEFAULT_PREFIX})')
    parser.add_argument('--model-dir', default=None, metavar='DIR',
                        help='Directory containing the Essentia models (default: ~/essentia_models)')
    parser.add_argument('--max-per-genre', type=int, default=200, metavar='N',
                        help='Max tracks per genre to use (default: 200)')
    parser.add_argument('--max-duration', type=int, default=240, metavar='SECS',
                        help='Seconds of audio analyzed per track (default: 240)')
    parser.add_argument('--segments', type=int, default=3, metavar='N',
                        help='Training samples extracted per track (default: 3)')
    parser.add_argument('--val-fraction', type=float, default=0.2, metavar='F',
                        help='Fraction of tracks held out for validation (default: 0.2)')
    parser.add_argument('--iters', type=int, default=500, help='Training iterations (default: 500)')
    parser.add_argument('--l2', type=float, default=1e-3, help='L2 regularization (default: 1e-3)')
    parser.add_argument('--seed', type=int, default=42, help='Random seed (default: 42)')
    args = parser.parse_args()

    model_dir = os.path.expanduser(args.model_dir) if args.model_dir else MODEL_DIR
    output_prefix = os.path.expanduser(args.output) if args.output else os.path.join(
        model_dir, CUSTOM_MODEL_DEFAULT_PREFIX)

    print("=" * 70)
    print("🎓 CUSTOM GENRE MODEL TRAINER")
    print("=" * 70)

    training_dir = Path(os.path.expanduser(args.training_dir))
    if not training_dir.is_dir():
        print(f"❌ Not a directory: {training_dir}")
        sys.exit(1)

    classes = find_training_classes(training_dir)
    if len(classes) < 2:
        print("❌ Need at least 2 genre folders with audio files inside.")
        print(f"   Found: {list(classes) or 'none'}")
        print("   Layout: training/<Genre Name>/*.mp3 — one folder per genre")
        sys.exit(1)

    class_names = list(classes.keys())
    print(f"\n📚 Found {len(class_names)} genres:")
    warned = False
    for name in class_names:
        note = " (background class — never written as a tag)" \
            if name.lower() in CUSTOM_IGNORE_CLASSES else ""
        print(f"   • {name}: {len(classes[name])} tracks{note}")
        if len(classes[name]) < 10:
            warned = True
    if warned:
        print("\n   ⚠️  Genres with fewer than 10 tracks will train poorly — add more if you can.")
    if not any(n.lower() in CUSTOM_IGNORE_CLASSES for n in class_names):
        print("\n   💡 TIP: add an 'Other' folder with a random mix of tracks from the")
        print("      rest of your library. It teaches the model when NOT to fire,")
        print("      which greatly reduces false positives.")

    emb_path = model_path(EMBEDDING_MODEL_FILE, model_dir)
    if not os.path.isfile(emb_path):
        print(f"\n❌ Embedding model missing: {emb_path}")
        print("   Run: bash download_models.sh")
        sys.exit(1)

    print(f"\n🔄 Loading embedding model ({EMBEDDING_DIM_NOTE})...")
    os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL', '3')
    import essentia
    essentia.log.warningActive = False
    essentia.log.infoActive = False
    from essentia.standard import TensorflowPredictEffnetDiscogs

    embedding_model = TensorflowPredictEffnetDiscogs(
        graphFilename=emb_path, output="PartitionedCall:1")

    # ------------------------------------------------------------------
    # Extract features
    # ------------------------------------------------------------------
    X_list, y_list, track_ids = [], [], []
    rng = np.random.default_rng(args.seed)
    total_tracks = sum(min(len(f), args.max_per_genre) for f in classes.values())
    done = 0
    failed = 0
    print(f"\n🎵 Extracting embeddings from {total_tracks} tracks "
          f"(~1-3s per track on CPU)...\n")

    for cls_idx, name in enumerate(class_names):
        files = list(classes[name])
        if len(files) > args.max_per_genre:
            files = [files[i] for i in rng.choice(len(files), args.max_per_genre, replace=False)]
        for f in files:
            done += 1
            try:
                feats = extract_track_features(
                    embedding_model, f, args.max_duration, args.segments)
            except Exception as e:
                failed += 1
                print(f"   [{done}/{total_tracks}] ⚠️  {f.name}: {e}")
                continue
            for vec in feats:
                X_list.append(vec)
                y_list.append(cls_idx)
                track_ids.append(done)
            if done % 10 == 0 or done == total_tracks:
                print(f"   [{done}/{total_tracks}] {name}: {f.name}")

    if failed:
        print(f"\n   ⚠️  {failed} tracks failed to analyze and were skipped")

    X = np.stack(X_list).astype(np.float32)
    y = np.array(y_list)
    track_ids = np.array(track_ids)
    print(f"\n📊 {X.shape[0]} training samples × {X.shape[1]} dims "
          f"from {len(np.unique(track_ids))} tracks")

    present = np.unique(y)
    if len(present) < 2:
        print("❌ After extraction, fewer than 2 genres have usable tracks. Cannot train.")
        sys.exit(1)

    # ------------------------------------------------------------------
    # Split by track (all segments of a track stay on the same side)
    # ------------------------------------------------------------------
    unique_tracks = np.unique(track_ids)
    track_labels = np.array([y[track_ids == t][0] for t in unique_tracks])
    track_val_mask = stratified_split(track_labels, args.val_fraction, args.seed)
    val_tracks = set(unique_tracks[track_val_mask].tolist())
    val_mask = np.isin(track_ids, list(val_tracks))

    feat_mean = X.mean(axis=0)
    feat_std = X.std(axis=0)
    feat_std[feat_std < 1e-6] = 1.0
    Xn = (X - feat_mean) / feat_std

    # ------------------------------------------------------------------
    # Train
    # ------------------------------------------------------------------
    print(f"\n🏋️  Training softmax classifier ({args.iters} iterations)...")
    W, b = train_softmax_regression(
        Xn[~val_mask], y[~val_mask], len(class_names),
        l2=args.l2, iters=args.iters, seed=args.seed)

    train_acc = float(np.mean(predict(Xn[~val_mask], W, b).argmax(axis=1) == y[~val_mask]))
    print(f"   Train accuracy: {train_acc:.1%}")

    val_accuracy = None
    if val_mask.any():
        # Per-track validation: average segment probabilities per track
        correct = 0
        per_class = {i: [0, 0] for i in range(len(class_names))}
        confusions = {}
        for t in sorted(val_tracks):
            m = track_ids == t
            p = predict(Xn[m], W, b).mean(axis=0)
            true = int(y[m][0])
            pred = int(p.argmax())
            per_class[true][1] += 1
            if pred == true:
                correct += 1
                per_class[true][0] += 1
            else:
                key = (class_names[true], class_names[pred])
                confusions[key] = confusions.get(key, 0) + 1
        val_accuracy = correct / len(val_tracks)
        print(f"\n✅ Validation accuracy: {val_accuracy:.1%} "
              f"({correct}/{len(val_tracks)} held-out tracks)")
        print("   Per genre:")
        for i, name in enumerate(class_names):
            ok, tot = per_class[i]
            if tot:
                print(f"   • {name}: {ok}/{tot}")
        if confusions:
            print("   Most confused (true → predicted):")
            for (a, bname), c in sorted(confusions.items(), key=lambda kv: -kv[1])[:5]:
                print(f"   • {a} → {bname}: {c}×")
        if val_accuracy < 0.7:
            print("\n   ⚠️  Below ~70% the model will mislabel a lot. Add more tracks per")
            print("      genre, or merge genres that are hard to tell apart.")

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------
    os.makedirs(os.path.dirname(output_prefix) or '.', exist_ok=True)
    np.savez(output_prefix + '.npz',
             W=W.astype(np.float32), b=b.astype(np.float32),
             feat_mean=feat_mean.astype(np.float32), feat_std=feat_std.astype(np.float32))
    meta = {
        'name': os.path.basename(output_prefix),
        'classes': class_names,
        'embedding_model': EMBEDDING_MODEL_FILE,
        'trained': datetime.now().isoformat(timespec='seconds'),
        'tracks_per_class': {n: len(classes[n]) for n in class_names},
        'segments_per_track': args.segments,
        'validation_accuracy': val_accuracy,
    }
    with open(output_prefix + '.json', 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    print(f"\n💾 Saved model: {output_prefix}.npz + .json")
    print("\n🎸 Use it when tagging:")
    print(f"   python tag_music.py /path/to/music --auto --custom-model {output_prefix}")
    if output_prefix == os.path.join(model_dir, CUSTOM_MODEL_DEFAULT_PREFIX):
        print("   (or just run tag_music.py — this location is auto-detected)")


if __name__ == '__main__':
    main()
