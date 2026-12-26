"""Semantic memory of human-approved repairs, searched with local FAISS (or cosine fallback)."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import struct
import urllib.request
from datetime import datetime, timezone

try:
    import faiss  # type: ignore
    import numpy as np  # type: ignore
    _HAS_FAISS = True
except ImportError:  # pragma: no cover
    faiss = None
    np = None
    _HAS_FAISS = False

from app.config import Settings

DIM = 1024


def _hash_embed_list(text: str) -> list[float]:
    """Offline lexical embedding: hashed identifiers, operators and character trigrams."""
    vec = [0.0] * DIM
    tokens = re.findall(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]{1,2}", text.lower())
    grams = tokens + [t[i : i + 3] for t in tokens if len(t) > 3 for i in range(len(t) - 2)]
    for gram in grams:
        h = int.from_bytes(hashlib.blake2b(gram.encode(), digest_size=8).digest(), "big")
        vec[h % DIM] += 1.0
    vec = [math.log1p(v) for v in vec]
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm else vec


def _pack_vec(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _unpack_vec(blob: bytes) -> list[float]:
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob))


def embed(text: str, settings: Settings):
    """Return (embedder_name, unit vector). Falls back to hashing if Ollama embeddings fail."""
    name = "hash-v1"
    raw_list: list[float] | None = None
    if settings.embedding_model:
        try:
            req = urllib.request.Request(
                f"{settings.ollama_base_url.rstrip('/')}/api/embed",
                data=json.dumps({"model": settings.embedding_model, "input": text[:6000]}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                vals = json.load(resp)["embeddings"][0]
            norm = math.sqrt(sum(float(v) * float(v) for v in vals))
            raw_list = [float(v) / norm for v in vals] if norm else [float(v) for v in vals]
            name = f"ollama:{settings.embedding_model}"
        except (OSError, KeyError, IndexError, ValueError):
            raw_list = None
    if raw_list is None:
        raw_list = _hash_embed_list(text)
    if _HAS_FAISS and np is not None:
        return name, np.array(raw_list, dtype="float32")
    return name, raw_list


class FixMemory:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        settings.sqlite_db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS fix_memory (run_id TEXT PRIMARY KEY, created_at TEXT, "
                "language TEXT, problem TEXT, diff TEXT, embedder TEXT, vector BLOB)"
            )

    @property
    def backend_name(self) -> str:
        return "FAISS IndexFlatIP" if _HAS_FAISS else "Cosine Vector Store (pure-Python fallback)"

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.settings.sqlite_db_path)

    def add(self, *, run_id: str, language: str, problem: str, diff: str) -> None:
        name, vec = embed(problem, self.settings)
        blob = vec.tobytes() if (_HAS_FAISS and hasattr(vec, "tobytes")) else _pack_vec(list(vec))
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO fix_memory VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), language,
                 problem[:4000], diff[:6000], name, blob),
            )

    def search(self, problem: str, language: str, k: int = 2, min_score: float = 0.35) -> list[dict]:
        name, query = embed(problem, self.settings)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT run_id, problem, diff, vector FROM fix_memory WHERE language = ? AND embedder = ?",
                (language, name),
            ).fetchall()
        if not rows:
            return []
        if _HAS_FAISS and np is not None and faiss is not None:
            matrix = np.vstack([np.frombuffer(r[3], dtype="float32") for r in rows])
            index = faiss.IndexFlatIP(matrix.shape[1])
            index.add(matrix)
            scores, ids = index.search(query.reshape(1, -1), min(k, len(rows)))
            return [
                {"run_id": rows[i][0], "score": round(float(s), 3), "diff": rows[i][2]}
                for s, i in zip(scores[0], ids[0])
                if i >= 0 and s >= min_score
            ]
        # Pure-Python fallback
        q_list = list(query)
        scored = []
        for r in rows:
            v = _unpack_vec(r[3])
            if len(v) != len(q_list):
                continue
            s = sum(a * b for a, b in zip(q_list, v))
            if s >= min_score:
                scored.append((s, r[0], r[2]))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [{"run_id": rid, "score": round(s, 3), "diff": diff} for s, rid, diff in scored[:k]]

    def count(self) -> int:
        with self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM fix_memory").fetchone()[0]
