from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any, Optional
from pathlib import Path


class AbstractDB(ABC):
    """Interface commune aux backends SQLite et PostgreSQL."""

    @abstractmethod
    async def init_schema(self, schema_file: str | Path = "./storage/schema.sql") -> None: ...

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    async def execute(self, query: str, params: tuple | list = ()) -> None: ...

    @abstractmethod
    async def execute_many(self, query: str, params_list: list[tuple]) -> None: ...

    @abstractmethod
    async def execute_and_return_id(self, query: str, params: tuple = ()) -> int: ...

    @abstractmethod
    async def fetch_all(self, query: str, params: tuple | list = ()) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def fetch_one(self, query: str, params: tuple | list = ()) -> Optional[dict[str, Any]]: ...

    @abstractmethod
    async def __aenter__(self) -> "AbstractDB": ...

    @abstractmethod
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None: ...
