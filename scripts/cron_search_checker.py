"""
Cron Job : relance les SearchRequests actives.
Exécuté toutes les 5 minutes sur Render (*/5 * * * *).
"""
import asyncio
import logging
import sys
import os

# Permet d'importer les modules du projet depuis ce script
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.settings import Settings
from services.search_service import SearchService


async def main() -> None:
    cfg = Settings()
    logging.basicConfig(
        level=cfg.LOG_LEVEL,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    logger = logging.getLogger(__name__)

    logger.info("▶️  cron_search_checker: starting")
    try:
        result = await SearchService.run_scheduled_searches()
        logger.info(f"✅ cron_search_checker: {result}")
    except Exception as e:
        logger.error(f"❌ cron_search_checker error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
