"""GIVEN — local vector store adapter. Working code; do not modify for the crux.

A deliberately simple **pool-pattern multi-tenant** vector store: one SQLite table,
brute-force numpy cosine search, a `tenant_id` column for logical isolation. This is the
simplest thing that runs fully offline with no Docker and no extra services, which keeps
the crux on *chunking*, not on infrastructure. See docs/adrs/0001-EXAMPLE-store-choice.md
for why SQLite+numpy over Qdrant/pgvector/OpenSearch — and what we gave up (it does NOT
scale; Phase 2 forces the re-architecture).

The store assumes **unit-normalized** vectors (Titan `normalize:true` and the offline fake
both produce them), so cosine similarity is a plain dot product.

Schema (chunks table):
    id          TEXT PRIMARY KEY   -- globally unique chunk id
    tenant_id   TEXT NOT NULL      -- pool-pattern isolation key
    doc_id      TEXT NOT NULL
    chunk_index INTEGER NOT NULL
    text        TEXT NOT NULL
    metadata    TEXT NOT NULL      -- JSON blob of the chunk's source_meta + extras
    embedding   BLOB NOT NULL      -- float32 vector, length == dim
    dim         INTEGER NOT NULL
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass
class StoredHit:
    """A search result row returned by the store (the crux maps this to app `Hit`)."""

    id: str
    doc_id: str
    chunk_index: int
    text: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


class VectorStore:
    def __init__(self, path: str = ":memory:") -> None:
        """`path` may be a file path or ':memory:'. Tests use ':memory:'."""
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chunks (
                id          TEXT PRIMARY KEY,
                tenant_id   TEXT NOT NULL,
                doc_id      TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                text        TEXT NOT NULL,
                metadata    TEXT NOT NULL,
                embedding   BLOB NOT NULL,
                dim         INTEGER NOT NULL
            )
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tenant ON chunks(tenant_id)"
        )
        self._conn.commit()

    def upsert(
        self,
        *,
        id: str,
        tenant_id: str,
        doc_id: str,
        chunk_index: int,
        text: str,
        metadata: dict[str, Any],
        embedding: list[float],
    ) -> None:
        """Insert/replace one embedded chunk. Vectors are stored as float32 bytes."""
        vec = np.asarray(embedding, dtype=np.float32)
        self._conn.execute(
            "INSERT OR REPLACE INTO chunks "
            "(id, tenant_id, doc_id, chunk_index, text, metadata, embedding, dim) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                id,
                tenant_id,
                doc_id,
                int(chunk_index),
                text,
                json.dumps(metadata, ensure_ascii=False),
                vec.tobytes(),
                int(vec.shape[0]),
            ),
        )
        self._conn.commit()

    def count(self, tenant_id: str | None = None) -> int:
        if tenant_id is None:
            cur = self._conn.execute("SELECT COUNT(*) FROM chunks")
        else:
            cur = self._conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE tenant_id = ?", (tenant_id,)
            )
        return int(cur.fetchone()[0])

    def search(
        self, query_vec: list[float], k: int, *, tenant_id: str
    ) -> list[StoredHit]:
        """Brute-force cosine (== dot product on normalized vectors) within a tenant.

        Tenant filter is applied FIRST (the pool-pattern isolation boundary), then we
        rank by similarity. O(n) per query — fine for a teaching corpus, the thing
        Phase 2 must fix at 50M docs.
        """
        rows = self._conn.execute(
            "SELECT id, doc_id, chunk_index, text, metadata, embedding, dim "
            "FROM chunks WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchall()
        if not rows:
            return []

        q = np.asarray(query_vec, dtype=np.float32)
        qn = np.linalg.norm(q) or 1.0
        q = q / qn

        scored: list[StoredHit] = []
        for row in rows:
            vec = np.frombuffer(row["embedding"], dtype=np.float32)
            if vec.shape[0] != q.shape[0]:
                # Dimension mismatch -> skip rather than crash (e.g. mixed-dim corpus).
                continue
            score = float(np.dot(q, vec))
            scored.append(
                StoredHit(
                    id=row["id"],
                    doc_id=row["doc_id"],
                    chunk_index=row["chunk_index"],
                    text=row["text"],
                    score=score,
                    metadata=json.loads(row["metadata"]),
                )
            )
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:k]

    def close(self) -> None:
        self._conn.close()
