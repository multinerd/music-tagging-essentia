"""Stream identity deliberately excludes container metadata and cover art."""

import hashlib
import subprocess
from pathlib import Path

import numpy as np


def signature(path):
    stat = path.stat()
    return f"{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}:{stat.st_ino}"


def ffmpeg(path, *args):
    res = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-vn",
            "-sn",
            "-dn",
            *args,
            "pipe:1",
        ],
        capture_output=True,
        check=False,
    )
    if res.returncode or not res.stdout:
        raise RuntimeError(
            res.stderr.decode(errors="replace").strip() or "No audio returned by ffmpeg"
        )
    return res.stdout


def audio_id(path):
    packet_hash = ffmpeg(path, "-c:a", "copy", "-f", "hash", "-hash", "sha256").decode().strip()
    if packet_hash == "SHA256=" + hashlib.sha256(b"").hexdigest() or not packet_hash.startswith(
        "SHA256="
    ):
        raise ValueError("Missing audio packets")
    return packet_hash.split("=", 1)[1]


def load(path, rate, seconds):
    """Use the first audio stream. FFmpeg fallback emits PCM directly in memory."""
    from essentia.standard import MonoLoader

    path = Path(path)
    # Video containers can select a different default track. Map explicitly.
    if path.suffix.lower() not in {".mkv", ".m4v", ".mp4"}:
        try:
            samples = MonoLoader(
                filename=str(path), sampleRate=rate, resampleQuality=1, audioStream=0
            )()
            if len(samples) and np.isfinite(samples).all():
                return samples[: rate * seconds] if seconds else samples
        except RuntimeError:
            pass
    limit = ["-t", str(seconds)] if seconds else []
    data = ffmpeg(path, *limit, "-ac", "1", "-ar", str(rate), "-f", "f32le")
    samples = np.frombuffer(data, dtype="<f4").copy()
    if not len(samples) or not np.isfinite(samples).all():
        raise ValueError("Empty or invalid audio")
    return samples
