from __future__ import annotations
import asyncpg
from typing import Any, Optional
from pathlib import Path
import logging

from storage.db_abstract import AbstractDB

logger = logging.getLogger(__name__)


class PostgresDB(AbstractDB):
    """Backend PostgreSQL utilisant asyncpg et un connection pool."""

    def __init__(self, cfg):
        self._database_url: str = cfg.DATABASE_URL
        self._pool: Optional[asyncpg.Pool] = None

    # ------------------------------------------------------------------
    # Placeholder adapter: ? → $1, $2, ...
    # ------------------------------------------------------------------
    @staticmethod
    def _adapt_query(query: str) -> str:
        idx = 0
        result = []
        for char in query:
            if char == "?":
                idx += 1
                result.append(f"${idx}")
            else:
                result.append(char)
        return "".join(result)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def connect(self) -> None:
        if self._pool is not None:
            return
        self._pool = await asyncpg.create_pool(self._database_url)
        logger.debug("✅ Connected to PostgreSQL")

    async def close(self) -> None:
        if self._pool:
            await self._pool.close()
            self._pool = None
            logger.debug("🔒 PostgreSQL pool closed")

    # ------------------------------------------------------------------
    # Schema init
    # ------------------------------------------------------------------
    async def init_schema(self, schema_file: str | Path = "./storage/schema.sql") -> None:
        schema_path = Path(schema_file)
        # Prefer schema_pg.sql when it lives alongside schema.sql
        pg_path = schema_path.parent / "schema_pg.sql"
        if pg_path.exists():
            schema_path = pg_path

        if not schema_path.exists():
            logger.warning(f"⚠️  Schema file not found: {schema_path}")
            return

        if not self._pool:
            await self.connect()

        schema_sql = schema_path.read_text(encoding="utf-8")
        statements = [s.strip() for s in schema_sql.split(";") if s.strip()]
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                for stmt in statements:
                    await conn.execute(stmt)
        logger.info(f"✅ Schema initialized from {schema_path}")

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------
    async def execute(self, query: str, params: tuple | list = ()) -> None:
        if not self._pool:
            await self.connect()
        q = self._adapt_query(query)
        async with self._pool.acquire() as conn:
            await conn.execute(q, *params)

    async def execute_many(self, query: str, params_list: list[tuple]) -> None:
        if not self._pool:
            await self.connect()
        q = self._adapt_query(query)
        async with self._pool.acquire() as conn:
            await conn.executemany(q, params_list)

    async def execute_and_return_id(self, query: str, params: tuple = ()) -> int:
        """INSERT et retourne l'id généré via RETURNING id."""
        if not self._pool:
            await self.connect()
        q = self._adapt_query(query) + " RETURNING id"
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(q, *params)
        return row["id"]

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------
    async def fetch_all(self, query: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        if not self._pool:
            await self.connect()
        q = self._adapt_query(query)
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(q, *params)
        return [dict(row) for row in rows]

    async def fetch_one(self, query: str, params: tuple | list = ()) -> Optional[dict[str, Any]]:
        if not self._pool:
            await self.connect()
        q = self._adapt_query(query)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(q, *params)
        return dict(row) if row else None

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------
    async def __aenter__(self) -> "PostgresDB":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()
