"""Single-writer SQLite store. Inference is cached independently of tag policy."""

import heapq
import json
import sqlite3
import time
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
 path TEXT PRIMARY KEY, signature TEXT NOT NULL, audio_id TEXT NOT NULL,
 completed TEXT, updated INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS by_audio ON files(audio_id);
CREATE TABLE IF NOT EXISTS results(
 audio_id TEXT NOT NULL, model TEXT NOT NULL, revision TEXT NOT NULL,
 predictions TEXT NOT NULL, embedding BLOB, analyzed INTEGER NOT NULL,
 PRIMARY KEY(audio_id,model,revision)
);
CREATE INDEX IF NOT EXISTS model_versions ON results(model,revision);
CREATE TABLE IF NOT EXISTS model_versions_used(
 revision TEXT PRIMARY KEY, model TEXT NOT NULL, duration_seconds INTEGER NOT NULL,
 package_version TEXT NOT NULL, weights_sha256 TEXT, metadata_sha256 TEXT
);
CREATE TABLE IF NOT EXISTS handled(
 path TEXT NOT NULL, audio_id TEXT NOT NULL, field TEXT NOT NULL,
 last_seen TEXT NOT NULL, action TEXT NOT NULL, updated INTEGER NOT NULL,
 PRIMARY KEY(path,audio_id,field)
);
CREATE TABLE IF NOT EXISTS failures(
 path TEXT PRIMARY KEY, reason TEXT NOT NULL, updated INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pending(
 path TEXT PRIMARY KEY, signature TEXT NOT NULL, since REAL NOT NULL
);
CREATE VIEW IF NOT EXISTS embeddings AS
 SELECT f.path, r.audio_id, r.revision, r.embedding AS vector, r.analyzed
 FROM files f JOIN results r ON f.audio_id=r.audio_id
 WHERE r.model='embedding' AND r.embedding IS NOT NULL;
"""


class Store:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30)
        try:
            self.db.execute("PRAGMA busy_timeout=30000")
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
        except sqlite3.OperationalError as exc:
            self.db.close()
            raise RuntimeError(f"Cannot initialize SQLite at {path}: {exc}. Check other writers and filesystem locking.") from exc

    def close(self):
        self.db.close()

    def record_models(self, revs, seconds, custom, maest_seconds=0):
        from importlib.metadata import version

        from .catalog import REGISTRY, digest

        with self.db:
            for model, revision in revs.items():
                info = REGISTRY.get(model, {})
                weights, metadata = info.get("pb"), info.get("json")
                if model == "custom":
                    weights, metadata = digest(str(custom) + ".npz"), digest(str(custom) + ".json")
                self.db.execute(
                    "INSERT OR IGNORE INTO model_versions_used VALUES (?,?,?,?,?,?)",
                    (revision, model, min(seconds, maest_seconds) if seconds and maest_seconds and model == "maest" else (maest_seconds if model == "maest" and maest_seconds else seconds), version("essentia-tensorflow"), weights, metadata),
                )

    def current(self, path):
        return self.db.execute(
            "SELECT signature,audio_id,completed FROM files WHERE path=?", (str(path),)
        ).fetchone()

    def stable(self, path, sig, settle):
        row = self.db.execute(
            "SELECT signature,since FROM pending WHERE path=?", (str(path),)
        ).fetchone()
        if row and row[0] == sig:
            return time.time() - row[1] >= settle
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO pending VALUES (?,?,?)", (str(path), sig, time.time())
            )
        return settle == 0

    def lookup(self, aid, revs):
        data = {}
        vector = None
        for name, rev in revs.items():
            row = self.db.execute(
                "SELECT predictions,embedding FROM results WHERE audio_id=? AND model=? AND revision=?",
                (aid, name, rev),
            ).fetchone()
            if row:
                data[name] = json.loads(row[0])
                if name == "embedding":
                    vector = row[1]
        return data, vector

    def cache_only(self, aid, revisions, values, vector):
        now = int(time.time())
        with self.db:
            for key, value in values.items():
                packed = json.dumps(
                    value, separators=(",", ":"), allow_nan=False, ensure_ascii=False
                )
                self.db.execute(
                    "INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?)",
                    (aid, key, revisions[key], packed, vector if key == "embedding" else None, now),
                )

    def save(self, path, sig, aid, revisions, values, vector):
        self.cache_only(aid, revisions, values, vector)
        now = int(time.time())
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO files VALUES (?,?,?,NULL,?)", (str(path), sig, aid, now)
            )

    def handled(self, path, aid):
        return {
            row[0]
            for row in self.db.execute(
                "SELECT field FROM handled WHERE path=? AND audio_id=?", (str(path), aid)
            )
        }

    def finish(self, path, sig, aid, policy, actions):
        now = int(time.time())
        with self.db:
            for field, (values, action) in actions.items():
                self.db.execute(
                    "INSERT OR REPLACE INTO handled VALUES (?,?,?,?,?,?)",
                    (str(path), aid, field, json.dumps(values), action, now),
                )
            self.db.execute(
                "UPDATE files SET signature=?,completed=?,updated=? WHERE path=? AND audio_id=?",
                (sig, policy, now, str(path), aid),
            )
            self.db.execute("DELETE FROM failures WHERE path=?", (str(path),))
            self.db.execute("DELETE FROM pending WHERE path=?", (str(path),))

    def failed(self, path, error):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO failures VALUES (?,?,?)",
                (str(path), str(error), int(time.time())),
            )
            self.db.execute("UPDATE files SET completed=NULL WHERE path=?", (str(path),))

    def similar(self, path, rev, n):
        row = self.db.execute(
            "SELECT audio_id,vector FROM embeddings WHERE path=? AND revision=?", (str(path), rev)
        ).fetchone()
        if not row:
            raise ValueError(
                "No matching cached embedding. Use the same --max-duration and path as the scan."
            )

        def unit(blob):
            vec = np.frombuffer(blob, dtype="<f4")
            return vec / max(float(np.linalg.norm(vec)), 1e-12)

        query = unit(row[1])
        # Rank cached rows locally. Only stat the best candidates on network storage.
        rows = self.db.execute(
            "SELECT audio_id,embedding FROM results WHERE model='embedding' AND revision=? AND audio_id<>? AND embedding IS NOT NULL",
            (rev, row[0]),
        )
        candidates = [(-float(query @ unit(blob)), aid) for aid, blob in rows]
        heapq.heapify(candidates)
        hits = []
        while candidates and len(hits) < n:
            neg, aid = heapq.heappop(candidates)
            for (name,) in self.db.execute(
                "SELECT path FROM files WHERE audio_id=? ORDER BY path", (aid,)
            ):
                if Path(name).is_file():
                    hits.append((-neg, name))
                    break
        return hits
