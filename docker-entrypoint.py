"""Pass CLI arguments directly, or use env-backed scan/watch presets."""

import os
import sys
from pathlib import Path

args = sys.argv[1:] or ["scan"]
script = "tag_music.py"
if args[0] == "train":
    script = "train_custom_genres.py"
    args = args[1:]
elif args[0] in ("watch", "scan"):
    command = args.pop(0)
    preset = [os.getenv("WATCH_DIR", "/music"), "--auto"]
    if command == "watch":
        preset.extend(["--watch", os.getenv("WATCH_MODE", "poll")])
    for key in (
        "GENRES",
        "MOODS",
        "GENRE_FORMAT",
        "GENRE_THRESHOLD",
        "MOOD_THRESHOLD",
        "MAX_DURATION",
        "MAEST_DURATION",
        "BPM",
        "BPM_PRIMARY",
        "GENRE_MAP",
    ):
        if os.getenv(key):
            preset.extend(["--" + key.lower().replace("_", "-"), os.environ[key]])
    if os.getenv("MODELS"):
        preset.extend(["--models", *os.environ["MODELS"].split()])
    if os.getenv("WRITE_FIELDS"):
        preset.extend(["--fields", *os.environ["WRITE_FIELDS"].split()])
    args = preset + args
os.execv(sys.executable, [sys.executable, str(Path(__file__).with_name(script)), *args])
