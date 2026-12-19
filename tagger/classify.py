"""Map raw, unfiltered model results to the requested metadata."""

import json

from .catalog import MULTI

FIELDS = {
    "mtg_jamendo_genre": "GENRE_JAMENDO",
    "mtg_jamendo_moodtheme": "MOOD",
    "mtg_jamendo_instrument": "INSTRUMENT",
    "mtg_jamendo_top50tags": "TAGS_JAMENDO",
    "mtt": "TAGS_MTT",
    "gender": "VOICE_GENDER",
}
# Custom-model classes with these names are treated as a negative/background
# class and never written as tags.
BACKGROUND = {"other", "_other", "none", "background"}


ALIASES = {
    "hiphop": "Hip Hop", "hip-hop": "Hip Hop", "acousticguitar": "Acoustic Guitar",
    "electricguitar": "Electric Guitar", "electricpiano": "Electric Piano",
    "drummachine": "Drum Machine", "easylistening": "Easy Listening",
    "popfolk": "Folk Pop", "poprock": "Pop Rock", "singersongwriter": "Singer-Songwriter",
    "deephouse": "Deep House", "drumnbass": "Drum and Bass", "drum n bass": "Drum and Bass",
    "rnb": "R&B", "dance-pop": "Dance Pop", "synth": "Synthesizer",
    "nonsad": "Non Sad", "psy-trance": "Psytrance",
}


def normalize(label):
    return ALIASES.get(label.casefold(), label)


def genre_map(path):
    if not path:
        return {}, set()
    data = json.loads(path.read_text(encoding="utf-8"))
    aliases = data.get("aliases", {})
    hide = data.get("hide", [])
    if (
        not isinstance(aliases, dict)
        or not isinstance(hide, list)
        or not all(isinstance(x, str) and x.strip() for x in [*aliases.values(), *hide])
    ):
        raise ValueError("Genre map needs string aliases and an array of labels to hide")
    return {k.casefold(): v.strip() for k, v in aliases.items()}, {v.casefold() for v in hide}


def genre_values(raw, style, mapping):
    aliases, hide = mapping
    # Split on triple dash
    parent, _, child = raw.partition("---")
    parent, child = parent.strip(), child.strip()
    full = f"{parent} - {child}" if child else parent
    formatted = {
        "raw": raw,
        "parent_child": full,
        "child_parent": f"{child} - {parent}" if child else parent,
        "child_only": child or parent,
        "split": full,
    }[style]
    if any(s.casefold() in hide for s in (raw, formatted)):
        return []
    mapped = aliases.get(raw.casefold(), aliases.get(formatted.casefold()))
    if style == "split" and child:
        parts = [parent, mapped or child]
    else:
        parts = [mapped or formatted]
    return [aliases.get(s.casefold(), s) for s in parts if s and s.casefold() not in hide]


def classify(values, cfg):
    # Each entry retains all model evidence that led to this exact output value.
    fields = {}
    evidence = {}

    def add(field, label, model, raw, score):
        if not (field.startswith("GENRE") and cfg.genre_format == "raw"):
            label = normalize(label)
        if not label.strip():
            return
        options = fields.setdefault(field, [])
        match = next((s for s in options if s.casefold() == label.casefold()), None)
        if match is None:
            options.append(label)
        if score is not None:
            evidence.setdefault(field, []).append(
                {
                    "value": match or label,
                    "source": model,
                    "label": raw,
                    "score": round(float(score), 7),
                }
            )

    # Custom user-trained genres (Amapiano, Gqom, ...) are additive and ranked
    # first because they are the most specific.
    for name in dict.fromkeys(("custom", cfg.primary, "maest", "genre_discogs400")):
        if name not in values:
            continue
        target = "GENRE" if name in ("custom", cfg.primary) else "GENRE_" + name.upper()
        threshold = cfg.custom_threshold if name == "custom" else cfg.genre_threshold
        used = 0
        for raw, score in sorted(values[name].items(), key=lambda x: -x[1]):
            if score < threshold / 100 or used >= cfg.genres:
                break
            if name == "custom" and raw.casefold() in BACKGROUND:
                continue
            labels = genre_values(raw, cfg.genre_format, cfg.mapping)
            if labels:
                used += 1
            for label in labels:
                add(target, label, name, raw, score)
    for name, scores in values.items():
        if name == "gender" and values.get("voice_instrumental", {}).get("voice", 0) <= 0.5:
            # A binary voice model has no "no singer" category.
            continue
        if name in {
            "custom",
            "embedding",
            "key",
            "percival",
            "tempocnn",
            "maest",
            "genre_discogs400",
        }:
            continue
        if name == "mtg_jamendo_moodtheme":
            field, threshold, limit = "MOOD", cfg.mood_threshold, cfg.moods
        else:
            field, threshold, limit = (
                FIELDS.get(name, name.upper()),
                cfg.multi_label_threshold,
                cfg.max_labels,
            )
        if name not in MULTI:
            limit, threshold = 1, 0
        for raw, score in sorted(scores.items(), key=lambda x: -x[1])[:limit]:
            if score >= threshold / 100:
                add(
                    field,
                    raw.replace("_", " ").title() if "---" not in raw else raw,
                    name,
                    raw,
                    score,
                )
    if "key" in values:
        item = values["key"]
        add("INITIALKEY", item["key"] + " " + item["scale"], "key", item["key"], item["strength"])
    for name in ("percival", "tempocnn"):
        if name in values:
            add("BPM_" + name.upper(), str(round(values[name]["bpm"])), name, "bpm", None)
    primary = next((name for name in (cfg.bpm_primary, "tempocnn", "percival") if name in values), None)
    if primary:
        add("BPM", str(round(values[primary]["bpm"])), primary, "bpm", None)
    if cfg.write == "custom":
        fields = {"ESSENTIA_PREDICTED_" + k: v for k, v in fields.items()}
        evidence = {"ESSENTIA_PREDICTED_" + k: v for k, v in evidence.items()}
    return fields, evidence


def bpm_diagnostics(values):
    if not all(name in values for name in ("percival", "tempocnn")):
        return None
    p, t = (float(values[name]["bpm"]) for name in ("percival", "tempocnn"))
    ratio = p / t
    if round(p) == round(t):
        status = "agreement"
    elif abs(ratio - 1) <= 0.03:
        status = "minor_deviation"
    elif abs(ratio - 0.5) <= 0.015:
        status = "percival_half_time"
    elif abs(ratio - 2) <= 0.06:
        status = "percival_double_time"
    else:
        status = "conflict"
    return {"percival": p, "tempocnn": t, "ratio": ratio, "status": status}
