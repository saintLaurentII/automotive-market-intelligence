"""
Cron Job : supprime les listings orphelins (sans association dans search_listings).
Exécuté toutes les 2 heures sur Render (0 */2 * * *).
"""
import asyncio
import logging
import sys
import os

# Permet d'importer les modules du projet depuis ce script
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.settings import Settings
from storage.db import DB


async def main() -> None:
    cfg = Settings()
    logging.basicConfig(
        level=cfg.LOG_LEVEL,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    logger = logging.getLogger(__name__)

    logger.info("▶️  cron_cleanup: starting")
    try:
        async with DB(cfg) as db:
            count_before = await db.fetch_one("SELECT COUNT(*) as count FROM listings")

            await db.execute("""
                DELETE FROM listings
                WHERE ad_id NOT IN (SELECT DISTINCT ad_id FROM search_listings)
                AND ad_id NOT IN (SELECT DISTINCT ad_id FROM match_reports)
            """)

            count_after = await db.fetch_one("SELECT COUNT(*) as count FROM listings")
            deleted = count_before["count"] - count_after["count"]
            logger.info(
                f"✅ cron_cleanup: {deleted} orphaned listings deleted "
                f"({count_after['count']} remaining)"
            )
    except Exception as e:
        logger.error(f"❌ cron_cleanup error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
