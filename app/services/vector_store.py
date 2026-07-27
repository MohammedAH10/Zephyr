import json
from datetime import datetime, timezone
from typing import Any

import lancedb
import pyarrow as pa

from app.core.config import settings


class ResearchVectorStore:
    def __init__(self):
        self.db = lancedb.connect(settings.vector_db_path)
        self.table_name = settings.vector_table_name

    def _schema(self) -> pa.Schema:
        return pa.schema(
            [
                pa.field("id", pa.string()),
                pa.field("vector", pa.list_(pa.float32(), settings.embedding_dimension)),
                pa.field("text", pa.string()),
                pa.field("paper_id", pa.string()),
                pa.field("title", pa.string()),
                pa.field("paper_url", pa.string()),
                pa.field("published_date", pa.string()),
                pa.field("categories", pa.string()),
                pa.field("tasks", pa.string()),
                pa.field("methods", pa.string()),
                pa.field("code_repos_json", pa.string()),
                pa.field("chunk_type", pa.string()),
                pa.field("source", pa.string()),
                pa.field("created_at", pa.string()),
                pa.field("updated_at", pa.string()),
            ]
        )

    def table(self):
        if self.table_name not in self.db.table_names():
            self.db.create_table(self.table_name, schema=self._schema())
        return self.db.open_table(self.table_name)

    def upsert(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0

        table = self.table()
        now = datetime.now(timezone.utc).isoformat()

        normalized_rows = []
        for row in rows:
            item = {
                "id": row["id"],
                "vector": row["vector"],
                "text": row["text"],
                "paper_id": row.get("paper_id", ""),
                "title": row.get("title", ""),
                "paper_url": row.get("paper_url", ""),
                "published_date": row.get("published_date", ""),
                "categories": ", ".join(row.get("categories", [])),
                "tasks": ", ".join(row.get("tasks", [])),
                "methods": ", ".join(row.get("methods", [])),
                "code_repos_json": json.dumps(row.get("code_repos", [])),
                "chunk_type": row.get("chunk_type", "metadata"),
                "source": row.get("source", "paperswithcode"),
                "created_at": row.get("created_at", now),
                "updated_at": now,
            }
            normalized_rows.append(item)

        for row in normalized_rows:
            safe_id = row["id"].replace("'", "''")
            try:
                table.delete(f"id = '{safe_id}'")
            except Exception:
                pass

        table.add(normalized_rows)
        return len(normalized_rows)

    def search(
        self,
        vector: list[float],
        limit: int = 5,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        table = self.table()
        query = table.search(vector)

        if category:
            safe_category = category.replace("'", "''")
            try:
                query = query.where(f"categories LIKE '%{safe_category}%'")
            except Exception:
                pass

        rows = query.limit(limit).to_list()

        results = []
        for row in rows:
            code_repos = []
            try:
                code_repos = json.loads(row.get("code_repos_json") or "[]")
            except Exception:
                code_repos = []

            results.append(
                {
                    "id": row.get("id"),
                    "score": row.get("_distance"),
                    "text": row.get("text"),
                    "paper_id": row.get("paper_id"),
                    "title": row.get("title"),
                    "paper_url": row.get("paper_url"),
                    "published_date": row.get("published_date"),
                    "categories": row.get("categories"),
                    "tasks": row.get("tasks"),
                    "methods": row.get("methods"),
                    "code_repos": code_repos,
                    "chunk_type": row.get("chunk_type"),
                    "source": row.get("source"),
                }
            )

        return results

    def categories(self) -> list[str]:
        table = self.table()
        rows = table.to_lance().to_table(columns=["categories"]).to_pylist()

        values: set[str] = set()
        for row in rows:
            for category in (row.get("categories") or "").split(","):
                category = category.strip()
                if category:
                    values.add(category)

        return sorted(values)


vector_store = ResearchVectorStore()
