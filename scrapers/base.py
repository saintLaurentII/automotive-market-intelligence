# scrapers/base.py
from typing import AsyncIterator, Dict, Any, Set
from domain.models import Listing, SearchRequest

class BaseScraper:
    name: str = "base"
    supported_countries: Set[str] = set()  # ex: {"France", "Allemagne"}

    async def search(self, query: SearchRequest) -> AsyncIterator[Listing]:
        raise NotImplementedError
