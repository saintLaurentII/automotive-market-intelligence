# workers/scheduler.py
"""
Scheduler pour les tâches périodiques (scraping régulier, cleanup, notifications).
Utilise APScheduler pour gérer les jobs de manière fiable.
"""

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from services.search_service import SearchService
from storage.repo import ListingRepo
from storage.db import DB
from core.settings import Settings
import logging

logger = logging.getLogger(__name__)
cfg = Settings()

scheduler = AsyncIOScheduler()

@scheduler.scheduled_job('interval', minutes=cfg.SCHEDULE_CHECKER_INTERVAL_MINUTES)
async def check_scheduled_searches():
    """
    Relance les SearchRequests actives si assez de temps a passé.
    Exécutée toutes les 5 minutes.
    """
    try:
        result = await SearchService.run_scheduled_searches()
        logger.info(f"✅ Scheduler check_scheduled_searches: {result}")
    except Exception as e:
        logger.error(f"❌ Erreur check_scheduled_searches: {e}", exc_info=True)


@scheduler.scheduled_job('interval', minutes=cfg.CLEANUP_ORPHANED_LISTINGS_INTERVAL_MINUTES)
async def cleanup_orphaned_listings():
    """
    Supprime les listings qui n'ont aucune association dans search_listings.
    Exécutée 1x par heure pour libérer l'espace disque.
    """
    try:
        async with DB(cfg) as db:
            # Compter avant
            count_before = await db.fetch_one(
                "SELECT COUNT(*) as count FROM listings"
            )
            
            # Supprimer les orphelines
            await db.execute("""
                DELETE FROM listings 
                WHERE ad_id NOT IN (SELECT DISTINCT ad_id FROM search_listings)
                AND ad_id NOT IN (SELECT DISTINCT ad_id FROM match_reports)

            """)
            
            # Compter après
            count_after = await db.fetch_one(
                "SELECT COUNT(*) as count FROM listings"
            )
            
            deleted = count_before["count"] - count_after["count"]
            logger.info(f"🧹 Cleanup orphaned listings: {deleted} supprimées ({count_after['count']} restantes)")
    except Exception as e:
        logger.error(f"❌ Erreur cleanup_orphaned_listings: {e}", exc_info=True)


def start_scheduler():
    """
    Démarre le scheduler.
    À appeler au démarrage de l'application FastAPI.
    """
    if cfg.SCHEDULER_ENABLED:
        scheduler.start()
        logger.info("✅ Scheduler démarré")
    else:
        logger.warning("⚠️ Scheduler désactivé (SCHEDULER_ENABLED=False)")


def stop_scheduler():
    """
    Arrête le scheduler.
    À appeler à l'arrêt de l'application FastAPI.
    """
    if scheduler.running:
        scheduler.shutdown()
        logger.info("⏹️ Scheduler arrêté")
