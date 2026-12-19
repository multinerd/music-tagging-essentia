"""Single inference path, loaded lazily in the process that does the work."""

import hashlib
import json
import logging
import time
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

import numpy as np

from . import audio
from .catalog import HEADS, REGISTRY, digest, path_for


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def revisions(models, seconds, custom, maest_seconds=0):
    shared = ["audio-v1", version("essentia-tensorflow"), seconds]
    revisions = {}
    for name in models:
        identity = [*shared, name, REGISTRY.get(name)]
        if name == "maest" and maest_seconds and (not seconds or maest_seconds < seconds):
            identity.extend(["maest-center-v1", maest_seconds])
        if name == "percival":
            identity.append("fresh-estimator-v2")
        if name in HEADS or name == "custom":
            identity.append(REGISTRY["embedding"])
        if name == "custom":
            identity.extend(digest(str(custom) + suffix) for suffix in (".npz", ".json"))
        revisions[name] = fingerprint(identity)
    return revisions


@lru_cache(None)
def model(root, name, custom):
    import essentia

    essentia.log.infoActive = False
    essentia.log.warningActive = False
    from essentia import standard as es

    if name == "percival":
        return es.PercivalBpmEstimator()
    if name == "key":
        return es.KeyExtractor()
    if name == "custom":
        with np.load(str(custom) + ".npz", allow_pickle=False) as z:
            net = {key: z[key] for key in ("W", "b", "feat_mean", "feat_std")}
        info = json.loads(Path(str(custom) + ".json").read_text(encoding="utf-8"))
        if info.get("embedding_sha256", REGISTRY["embedding"]["pb"]) != REGISTRY["embedding"]["pb"]:
            raise ValueError("Custom classifier needs a different embedding model")
        return net, info
    graph = str(path_for(root, name))
    info = json.loads(path_for(root, name, "json").read_text())
    if name == "embedding":
        return es.TensorflowPredictEffnetDiscogs(
            graphFilename=graph, output="PartitionedCall:1", lastPatchMode="repeat"
        )
    if name == "tempocnn":
        return es.TempoCNN(graphFilename=graph, lastPatchMode="repeat")
    schema = info["schema"]
    output = next(x["name"] for x in schema["outputs"] if x.get("output_purpose") == "predictions")
    if name == "maest":
        # lastPatchMode='repeat' keeps tracks shorter than the 30s patch
        # size analyzable (discard mode errors out on them)
        predictor = es.TensorflowPredictMAEST(
            graphFilename=graph, output=output, lastPatchMode="repeat"
        )
    else:
        predictor = es.TensorflowPredict2D(
            graphFilename=graph, input=schema["inputs"][0]["name"], output=output
        )
    return predictor, info["classes"]


def probabilities(scores, labels):
    values = np.asarray(scores)
    if not values.size or values.shape[-1] != len(labels) or not np.isfinite(values).all():
        raise ValueError(f"Invalid predictions {values.shape} for {len(labels)} classes")
    mean = values.reshape(-1, len(labels)).mean(axis=0)
    return dict(zip(labels, mean.tolist()))


def predict_custom(classifier, vector):
    net, info = classifier
    x = (vector - net["feat_mean"]) / net["feat_std"]
    logits = x @ net["W"] + net["b"]
    if info.get("activation") == "sigmoid":
        scores = 1 / (1 + np.exp(-np.clip(logits, -60, 60)))
    else:
        exp = np.exp(logits - logits.max())
        scores = exp / exp.sum()
    return probabilities(scores, info["classes"])


def analyze(path, names, root, seconds, custom, pooled=None, maest_seconds=0):
    """Return all labels before filtering. Retain successes on partial failure."""
    from functools import cache

    @cache
    def signal(rate):
        return audio.load(path, rate, seconds)

    # EffNet embeddings feed moods, the EffNet genre head and custom models.
    @cache
    def frames():
        data = model(root, "embedding", custom)(signal(16000))
        data = np.asarray(data, dtype=np.float32).reshape(-1, 1280)
        if not data.size or not np.isfinite(data).all():
            raise ValueError("Invalid EffNet features")
        return data

    values = {}
    errors = {}
    for name in names:
        try:
            started = time.monotonic()
            before = model.cache_info()
            if name == "percival":
                from essentia.standard import PercivalBpmEstimator

                operator = PercivalBpmEstimator()
            else:
                operator = model(root, name, custom)
            if name == "maest":
                logging.getLogger(__name__).info("%s | model=maest | predictor=%s | setup=%.2fs", path, "cached" if model.cache_info().hits > before.hits else "new", time.monotonic() - started)
            if name == "embedding":
                pooled = frames().mean(axis=0).astype("<f4").tobytes()
                result = {"dimensions": 1280, "pooling": "mean", "dtype": "float32-le"}
            elif name == "custom":
                vector = (
                    np.frombuffer(pooled, dtype="<f4")
                    if pooled is not None
                    else frames().mean(axis=0)
                )
                result = predict_custom(operator, vector)
            elif name == "key":
                key, scale, strength = operator(signal(44100))
                result = {"key": key, "scale": scale, "strength": float(strength)}
            elif name == "percival":
                result = {"bpm": float(operator(signal(44100)))}
            elif name == "tempocnn":
                bpm, local, confidence = operator(signal(11025))
                result = {
                    "bpm": float(bpm),
                    "local_bpm": np.asarray(local).tolist(),
                    "local_probabilities": np.asarray(confidence).tolist(),
                }
            else:
                predictor, labels = operator
                data = signal(16000) if name == "maest" else frames()
                if name == "maest":
                    if maest_seconds and len(data) > maest_seconds * 16000:
                        length = maest_seconds * 16000
                        offset = (len(data) - length) // 2
                        data = data[offset:offset + length]
                    inference_started = time.monotonic()
                    result = probabilities(predictor(data), labels)
                    logging.getLogger(__name__).info("%s | model=maest | audio=%.1fs | inference=%.2fs", path, len(data) / 16000, time.monotonic() - inference_started)
                else:
                    result = probabilities(predictor(data), labels)
            if "bpm" in result and result["bpm"] <= 0:
                raise ValueError("No tempo detected")
            json.dumps(result, allow_nan=False)
            values[name] = result
        except Exception as exc:  # noqa: BLE001 - isolate errors from different model backends
            errors[name] = f"{type(exc).__name__}: {exc}"
        finally:
            logging.getLogger(__name__).info("%s | model=%s | elapsed=%.2fs", path, name, time.monotonic() - started)
    return values, pooled, errors
