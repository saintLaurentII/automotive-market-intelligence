from __future__ import annotations
import aiosqlite
from typing import Any, Optional
from pathlib import Path
import logging
from core.settings import Settings
from storage.db_abstract import AbstractDB

logger = logging.getLogger(__name__)
cfg = Settings()


class SQLiteDB(AbstractDB):
    """Backend SQLite async (développement local)."""

    def __init__(self, cfg):
        self.db_path = Path(cfg.DB_PATH)
        self._conn: Optional[aiosqlite.Connection] = None

    async def init_schema(self, schema_file: str | Path = "./storage/schema.sql") -> None:
        """Initialise la base de données depuis un fichier schema.sql."""
        schema_path = Path(schema_file)
        if not schema_path.exists():
            logger.warning(f"⚠️  Schema file not found: {schema_path}")
            return
        
        if not self._conn:
            await self.connect()
        
        schema_sql = schema_path.read_text(encoding="utf-8")
        await self._conn.executescript(schema_sql)
        await self._conn.commit()
        logger.info(f"✅ Schema initialized from {schema_path}")

    async def connect(self) -> None:
        """Établit la connexion et configure les pragmas SQLite."""
        if self._conn is not None:
            return
        
        # Créer le dossier parent si nécessaire
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        self._conn = await aiosqlite.connect(str(self.db_path))
        
        # Activer WAL mode pour meilleures performances concurrentes
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._conn.execute("PRAGMA synchronous=NORMAL;")
        
        logger.debug(f"✅ Connected to database: {self.db_path}")
    
    async def close(self) -> None:
        """Ferme la connexion proprement."""
        if self._conn:
            await self._conn.close()
            self._conn = None
            logger.debug(f"🔒 Database connection closed: {self.db_path}")
    
    async def execute(self, query: str, params: tuple | dict = ()) -> aiosqlite.Cursor:
        """Exécute une requête SQL (INSERT, UPDATE, DELETE)."""
        if not self._conn:
            await self.connect()
        
        cursor = await self._conn.execute(query, params)
        await self._conn.commit()
        return cursor

    async def execute_and_return_id(self, query: str, params: tuple = ()) -> int:
        """INSERT et retourne le lastrowid."""
        cursor = await self.execute(query, params)
        return cursor.lastrowid
    
    async def execute_many(self, query: str, params_list: list[tuple | dict]) -> None:
        """Exécute une requête SQL en batch."""
        if not self._conn:
            await self.connect()
        
        await self._conn.executemany(query, params_list)
        await self._conn.commit()
    
    async def fetch_all(self, query: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        """Exécute une requête SELECT et retourne toutes les lignes."""
        if not self._conn:
            await self.connect()
        
        self._conn.row_factory = aiosqlite.Row
        cursor = await self._conn.execute(query, params)
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]
    
    async def fetch_one(self, query: str, params: tuple | dict = ()) -> Optional[dict[str, Any]]:
        """Exécute une requête SELECT et retourne une seule ligne."""
        if not self._conn:
            await self.connect()
        
        self._conn.row_factory = aiosqlite.Row
        cursor = await self._conn.execute(query, params)
        row = await cursor.fetchone()
        return dict(row) if row else None
    
    # Context manager pour utilisation avec async with
    async def __aenter__(self) -> "SQLiteDB":
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()


# ------------------------------------------------------------------
# Factory — sélectionne automatiquement le bon backend
# ------------------------------------------------------------------
def get_db(cfg) -> AbstractDB:
    """Retourne un SQLiteDB ou PostgresDB selon la config."""
    if cfg.DATABASE_URL:
        from storage.db_postgres import PostgresDB
        return PostgresDB(cfg)
    return SQLiteDB(cfg)


# Alias rétro-compatible : `from storage.db import DB` continue de fonctionner
DB = get_db
