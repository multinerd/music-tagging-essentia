"""Format adapters and one common fill-once / overwrite policy."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

import mutagen
from mutagen import id3, mp4
from mutagen.apev2 import APEv2
from mutagen.asf import ASF
from mutagen.mp3 import MP3

from .audio import audio_id, signature

ID3_KEYS = {"GENRE": "TCON", "MOOD": "TMOO", "BPM": "TBPM", "INITIALKEY": "TKEY"}
ASF_KEYS = {
    "GENRE": "WM/Genre",
    "MOOD": "WM/Mood",
    "INITIALKEY": "WM/InitialKey",
    "BPM": "WM/BeatsPerMinute",
}
MP4_KEYS = {"GENRE": "©gen", "BPM": "tmpo", "INITIALKEY": "----:com.apple.iTunes:initialkey"}


def confidence_field(field):
    return (field if field.startswith("ESSENTIA_") else "ESSENTIA_" + field) + "_CONFIDENCE"


class Media:
    def __init__(self, path):
        self.path = path
        self.obj = mutagen.File(path)
        if self.obj is None:
            raise ValueError(f"No tag writer for {path.suffix}")
        if self.obj.tags is None:
            self.obj.add_tags()
        self.tags = self.obj.tags
        if self.tags is None:
            raise ValueError("No supported metadata container")
        if self.legacy_trailer() is not None:
            # The default loader synthesizes a COMM frame from the ID3v1
            # trailer. Do not materialize the synthetic frame in ID3v2.
            try:
                on_disk = id3.ID3(path, load_v1=False)
            except id3.ID3NoHeaderError:
                on_disk = id3.ID3()
            for comment in self.tags.getall("COMM"):
                if comment.HashKey not in on_disk:
                    del self.tags[comment.HashKey]

    def field_names(self):
        # Iterating Vorbis tags directly yields (name, value) pairs.
        return self.tags.keys()

    def key(self, field):
        if isinstance(self.tags, id3.ID3):
            want = ID3_KEYS.get(field, "TXXX:" + field)
        elif isinstance(self.obj, mp4.MP4):
            want = MP4_KEYS.get(field, "----:com.apple.iTunes:" + field)
        elif isinstance(self.obj, ASF):
            want = ASF_KEYS.get(field, field)
        else:
            want = field
        return next((k for k in self.field_names() if k.casefold() == want.casefold()), want)

    def get(self, field):
        value = self.tags.get(self.key(field))
        if value is None and isinstance(self.tags, id3.ID3) and field in ID3_KEYS:
            # Preserve older taggers' TXXX:MOOD etc. when filling missing fields.
            value = next(
                (v for v in self.tags.getall("TXXX") if v.desc.casefold() == field.casefold()),
                None,
            )
        if value is None:
            return []
        if isinstance(self.tags, id3.ID3):
            return [str(x) for x in value.text]
        if isinstance(self.tags, APEv2):
            return str(value).split("\0")
        return [x.decode("utf-8") if isinstance(x, bytes) else str(x) for x in value]

    def legacy_trailer(self):
        if isinstance(self.obj, MP3) and self.path.stat().st_size >= 128:
            with self.path.open("rb") as stream:
                stream.seek(-128, os.SEEK_END)
                trailer = stream.read()
                if trailer.startswith(b"TAG"):
                    return trailer
        return None

    def comments(self):
        if isinstance(self.tags, id3.ID3):
            return (
                self.legacy_trailer(),
                sorted(
                    (frame.lang, frame.desc, tuple(frame.text))
                    for frame in self.tags.getall("COMM")
                ),
                sorted(
                    (frame.desc, tuple(frame.text))
                    for frame in self.tags.getall("TXXX")
                    if frame.desc.casefold() in ("comment", "description", "comments")
                ),
            )
        return {
            k.casefold(): str(self.tags[k])
            for k in self.field_names()
            if k.casefold() in ("©cmt", "comment", "description", "wm/comments", "comments")
        }

    def change(self, field, values):
        key = self.key(field)
        if not values:
            if key in self.tags:
                del self.tags[key]
        elif isinstance(self.tags, id3.ID3):
            if key.startswith("TXXX:"):
                frame = id3.TXXX(encoding=3, desc=key[5:], text=values)
            else:
                frame = getattr(id3, key)(encoding=3, text=values)
            self.tags.add(frame)
        elif isinstance(self.obj, mp4.MP4):
            if key == "tmpo":
                self.tags[key] = [int(values[0])]
            elif key.startswith("----:"):
                self.tags[key] = [
                    mp4.MP4FreeForm(v.encode(), dataformat=mp4.AtomDataType.UTF8) for v in values
                ]
            else:
                self.tags[key] = values
        elif isinstance(self.tags, APEv2):
            self.tags[key] = "\0".join(values)
        else:
            self.tags[key] = values

    def save(self):
        # Mutagen regenerates an existing ID3v1 trailer from v2 frames on save.
        # Its comment can be different from every v2 comment, so retain it verbatim.
        trailer = self.legacy_trailer()
        self.obj.save()
        if trailer is not None:
            if self.legacy_trailer() is None:
                raise ValueError("Could not preserve legacy ID3v1 metadata")
            with self.path.open("r+b") as stream:
                stream.seek(-128, os.SEEK_END)
                stream.write(trailer)


class Matroska:
    """Change only global Simple tags. Leave scoped tags inside the original container."""

    def __init__(self, path):
        self.path = path
        xml = subprocess.run(
            ["mkvextract", str(path), "tags"], capture_output=True, check=True
        ).stdout
        self.tree = ET.Element("Tags")
        if xml.strip():
            for tag in ET.fromstring(xml).findall("Tag"):
                if not any(node.tag.endswith("UID") for node in tag.findall("Targets/*")):
                    self.tree.append(tag)

    def entries(self, field):
        for tag in self.tree.findall("Tag"):
            for simple in tag.findall("Simple"):
                if simple.findtext("Name", "").casefold() == field.casefold():
                    yield tag, simple

    def get(self, field):
        return [x.findtext("String", "") for _, x in self.entries(field)]

    def comments(self):
        return self.get("COMMENT") + self.get("COMMENTS") + self.get("DESCRIPTION")

    def change(self, field, values):
        for tag, simple in list(self.entries(field)):
            tag.remove(simple)
        node = next((t for t in self.tree.findall("Tag") if not t.findall("Targets/*")), None)
        if node is None:
            node = ET.SubElement(self.tree, "Tag")
            ET.SubElement(node, "Targets")
        for label in values:
            item = ET.SubElement(node, "Simple")
            ET.SubElement(item, "Name").text = field
            ET.SubElement(item, "String").text = label

    def save(self):
        for tag in self.tree.findall("Tag"):
            if not tag.findall("Simple"):
                self.tree.remove(tag)
        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder) / "global.xml"
            ET.ElementTree(self.tree).write(filename, encoding="utf-8", xml_declaration=True)
            res = subprocess.run(
                ["mkvpropedit", str(self.path), "--tags", f"global:{filename}"],
                capture_output=True,
                check=False,
                text=True,
            )
            if res.returncode:
                raise RuntimeError(res.stdout + res.stderr)


def adapter(path):
    return Matroska(path) if path.suffix.lower() == ".mkv" else Media(path)


def plan(media, fields, evidence, handled, cfg):
    changes = {}
    actions = {}
    for field, labels in fields.items():
        if cfg.fields and field.removeprefix("ESSENTIA_PREDICTED_") not in cfg.fields:
            continue
        if field in handled and not (cfg.reapply or cfg.overwrite):
            continue
        before = media.get(field)
        if before and not cfg.overwrite:
            actions[field] = (before, "preserved")
            continue
        conf = confidence_field(field)
        old = media.get(conf)
        scores = evidence.get(field)
        desired = (
            [json.dumps(scores, separators=(",", ":"), ensure_ascii=False)]
            if scores and cfg.confidence_tags
            else []
        )
        if old and not cfg.overwrite and before != labels:
            # Do not pair an orphaned score with a new prediction.
            actions[field] = (before, "preserved orphaned confidence")
            continue
        if labels != before:
            changes[field] = labels
        if old != desired and (cfg.overwrite or not old):
            changes[conf] = desired
        actions[field] = (labels, "written" if field in changes or conf in changes else "unchanged")
    return changes, actions


def apply(path, sig, aid, fields, evidence, handled, cfg):
    if cfg.write == "none":
        return {}, {}
    original = adapter(path)
    changes, actions = plan(original, fields, evidence, handled, cfg)
    if not changes or cfg.dry_run:
        return changes, actions
    if path.stat().st_nlink > 1:
        raise ValueError(
            "Multiple hard links. Skipping atomic replacement to preserve link relationships."
        )
    if path.is_symlink():
        raise ValueError("Refusing to replace a symbolic link")
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".essentia-", suffix=".tmp", delete=False
    ) as out:
        staged = Path(out.name)
    try:
        shutil.copy2(path, staged)
        src = path.stat()
        dst = staged.stat()
        if (src.st_uid, src.st_gid) != (dst.st_uid, dst.st_gid):
            os.chown(staged, src.st_uid, src.st_gid)
        as_type = type(original)
        writer = as_type(staged)
        for field, values in changes.items():
            writer.change(field, values)
        writer.save()
        check = as_type(staged)
        if check.comments() != original.comments():
            raise ValueError("Comment check failed")
        for field, labels in changes.items():
            if check.get(field) != labels:
                raise ValueError(f"Could not verify {field} after writing")
        if audio_id(staged) != aid:
            raise ValueError("Audio packet verification failed")
        if signature(path) != sig:
            raise ValueError("Source changed during tag update")
        with staged.open("rb") as stream:
            os.fsync(stream.fileno())
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)
    return changes, actions
