"""Pinned model pairs. Only the explicit download command needs the network."""

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from shutil import copyfileobj
from urllib.request import urlopen

REGISTRY = json.loads(Path(__file__).with_name("models.json").read_text())
# Model directory (overridable with --model-dir)
MODEL_DIR = Path(os.getenv("MODEL_DIR", "~/essentia_models")).expanduser()
# Supported audio file extensions and video containers.
# Tag writing uses an appropriate writer for each supported format.
AUDIO_EXTENSIONS = {
    ".flac",
    ".mp3",
    ".ogg",
    ".oga",
    ".opus",
    ".m4a",
    ".m4b",
    ".mp4",
    ".aac",
    ".wma",
    ".aiff",
    ".aif",
    ".wav",
    ".wv",
    ".ape",
    ".mpc",
    ".mp+",
    ".dsf",
    ".mkv",
    ".m4v",
}
BUILTINS = ("key", "percival")
BASE = ("embedding", "genre_discogs400", "mtg_jamendo_moodtheme")
HEADS = set(REGISTRY) - {"embedding", "maest", "tempocnn"}
MULTI = {m for m in HEADS if m.startswith("mtg_")} | {"mtt", "genre_discogs400", "maest"}
GROUPS = {
    "default": BASE,
    "all": (*REGISTRY, *BUILTINS),
    "moods": tuple(m for m in REGISTRY if m.startswith("mood_")) + ("mtg_jamendo_moodtheme",),
    "characteristics": ("danceability", "voice_instrumental", "gender", "tonal_atonal", "timbre"),
    "listening": tuple(m for m in REGISTRY if m.startswith(("approachability", "engagement"))),
    "autotags": ("mtt", "mtg_jamendo_top50tags"),
}


def expand(names):
    selected = []
    for name in names:
        for m in GROUPS.get(name, (name,)):
            if m not in REGISTRY and m not in BUILTINS and m != "custom":
                raise ValueError(f"Unknown model {m!r}. See --list-models")
            if m not in selected:
                selected.append(m)
    if "gender" in selected and "voice_instrumental" not in selected:
        selected.append("voice_instrumental")
    if "embedding" in selected:
        selected.remove("embedding")
        selected.insert(0, "embedding")
    elif any(m in HEADS or m == "custom" for m in selected):
        selected.insert(0, "embedding")
    return selected


def path_for(root, model, suffix="pb"):
    return Path(root) / (REGISTRY[model]["url"].rsplit("/", 1)[1] + "." + suffix)


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def ensure(root, models, download=False):
    for model in models:
        if model not in REGISTRY:
            continue
        for ext in ("json", "pb"):
            dest = path_for(root, model, ext)
            expected = REGISTRY[model][ext]
            if dest.is_file() and digest(dest) == expected:
                continue
            if not download:
                raise ValueError(
                    f"Missing or mismatched {dest}. Run --download {model} with the same --model-dir"
                )
            dest.parent.mkdir(parents=True, exist_ok=True)
            url = REGISTRY[model]["url"] + "." + ext
            for i in range(3):
                print(f"Downloading {dest.name} ({i + 1}/3)", flush=True)
                with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
                    tmp = Path(f.name)
                try:
                    with urlopen(url, timeout=90) as response, tmp.open("wb") as out:
                        copyfileobj(response, out)
                    if digest(tmp) != expected:
                        raise ValueError(
                            f"Checksum mismatch for {url}. Check upstream version before updating the manifest."
                        )
                    tmp.chmod(0o644)
                    tmp.replace(dest)
                    break
                except (OSError, ValueError) as exc:
                    if i == 2:
                        raise RuntimeError(f"{url}: {exc}") from exc
                    time.sleep(2**i)
                finally:
                    tmp.unlink(missing_ok=True)
