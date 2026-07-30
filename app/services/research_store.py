import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.core.config import settings
from app.models.research import IntelligenceRecord, ResearchDocument


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ResearchStore:
    def __init__(self, db_path: str | None = None):
        self.db_path = Path(db_path or settings.intelligence_db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    author TEXT NOT NULL DEFAULT '',
                    published_at TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    content_hash TEXT NOT NULL UNIQUE,
                    summary TEXT NOT NULL DEFAULT '',
                    concepts_json TEXT NOT NULL DEFAULT '[]',
                    importance_json TEXT NOT NULL DEFAULT '{}',
                    overall_score REAL NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_source ON documents(source)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_published ON documents(published_at)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_score ON documents(overall_score)")

    def has_hash(self, content_hash: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM documents WHERE content_hash = ? LIMIT 1",
                (content_hash,),
            ).fetchone()
        return row is not None

    def upsert_processed(
        self,
        document: ResearchDocument,
        content_hash: str,
        summary: str,
        concepts: list[dict[str, Any]],
        importance: dict[str, float],
    ) -> None:
        now = utc_now()
        overall_score = float(importance.get("overall", 0.0))

        with self.connect() as conn:
            existing = conn.execute(
                "SELECT created_at FROM documents WHERE id = ?",
                (document.id,),
            ).fetchone()
            created_at = existing["created_at"] if existing else now

            conn.execute(
                """
                INSERT INTO documents (
                    id, source, url, title, author, published_at, content,
                    tags_json, metadata_json, content_hash, summary,
                    concepts_json, importance_json, overall_score,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source = excluded.source,
                    url = excluded.url,
                    title = excluded.title,
                    author = excluded.author,
                    published_at = excluded.published_at,
                    content = excluded.content,
                    tags_json = excluded.tags_json,
                    metadata_json = excluded.metadata_json,
                    content_hash = excluded.content_hash,
                    summary = excluded.summary,
                    concepts_json = excluded.concepts_json,
                    importance_json = excluded.importance_json,
                    overall_score = excluded.overall_score,
                    updated_at = excluded.updated_at
                """,
                (
                    document.id,
                    document.source,
                    document.url,
                    document.title,
                    document.author,
                    document.published_at,
                    document.content,
                    json.dumps(document.tags),
                    json.dumps(document.metadata),
                    content_hash,
                    summary,
                    json.dumps(concepts),
                    json.dumps(importance),
                    overall_score,
                    created_at,
                    now,
                ),
            )

    def _row_to_record(self, row: sqlite3.Row) -> IntelligenceRecord:
        return IntelligenceRecord(
            id=row["id"],
            source=row["source"],
            url=row["url"],
            title=row["title"],
            author=row["author"],
            published_at=row["published_at"],
            content=row["content"],
            tags=json.loads(row["tags_json"] or "[]"),
            metadata=json.loads(row["metadata_json"] or "{}"),
            content_hash=row["content_hash"],
            summary=row["summary"],
            concepts=json.loads(row["concepts_json"] or "[]"),
            importance=json.loads(row["importance_json"] or "{}"),
            overall_score=float(row["overall_score"] or 0.0),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def recent(self, limit: int = 10) -> list[IntelligenceRecord]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM documents
                ORDER BY COALESCE(NULLIF(published_at, ''), created_at) DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def important(self, limit: int = 10, min_score: float = 0.65) -> list[IntelligenceRecord]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM documents
                WHERE overall_score >= ?
                ORDER BY overall_score DESC, COALESCE(NULLIF(published_at, ''), created_at) DESC
                LIMIT ?
                """,
                (min_score, limit),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def search(self, query: str, limit: int = 10) -> list[IntelligenceRecord]:
        terms = [term.strip().lower() for term in query.split() if len(term.strip()) > 2]
        if not terms:
            return []

        where = " OR ".join(
            [
                "LOWER(title) LIKE ?",
                "LOWER(summary) LIKE ?",
                "LOWER(content) LIKE ?",
                "LOWER(tags_json) LIKE ?",
                "LOWER(concepts_json) LIKE ?",
            ]
            * len(terms)
        )
        params: list[Any] = []
        for term in terms:
            like = f"%{term}%"
            params.extend([like, like, like, like, like])

        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM documents
                WHERE {where}
                ORDER BY overall_score DESC, COALESCE(NULLIF(published_at, ''), created_at) DESC
                LIMIT ?
                """,
                (*params, limit),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS count FROM documents").fetchone()["count"]
            by_source = conn.execute(
                "SELECT source, COUNT(*) AS count FROM documents GROUP BY source ORDER BY count DESC"
            ).fetchall()
            avg_score = conn.execute(
                "SELECT AVG(overall_score) AS score FROM documents"
            ).fetchone()["score"]

        return {
            "total_documents": total,
            "average_score": round(float(avg_score or 0.0), 3),
            "by_source": [{"source": row["source"], "count": row["count"]} for row in by_source],
        }


research_store = ResearchStore()
