# workers/worker.py
"""
Standalone worker service for scraping jobs.
Polls database queue for pending jobs and executes them.
"""

import sys
import os
import logging
from pathlib import Path
from core.settings import Settings

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

cfg = Settings()

# Configure logging BEFORE any project imports (basicConfig is no-op if handlers already exist)
logging.basicConfig(
    level=getattr(logging, cfg.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
# logging.getLogger("scrapers").setLevel(logging.DEBUG)
logging.getLogger("httpx").setLevel(logging.CRITICAL)
logging.getLogger("asyncio").setLevel(logging.CRITICAL)
logging.getLogger("aiosqlite").setLevel(logging.CRITICAL)
logging.getLogger("httpcore").setLevel(logging.CRITICAL)

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo
from storage.repo import ScrapingJobRepo, SearchRequestRepo, UserRepo
from workers.jobs import run_job_once
from domain.models import ScrapingJob

logger = logging.getLogger(__name__)

WORKER_ID = os.getenv("WORKER_ID", "worker-default")
POLL_INTERVAL = 5  # secondes
JOB_TIMEOUT_SECONDS = 3600  # 1 heure


async def worker_main():
    """
    Boucle infinie: poll la DB pour jobs pending, exécute, met à jour status.
    """
    logger.info(f"🚀 Worker {WORKER_ID} started")
    
    while True:
        try:
            # 1) Chercher un job pending (non-bloquant)
            job = await ScrapingJobRepo.find_by_status_first("pending")
            
            if not job:
                logger.debug(f"No pending jobs, sleeping {POLL_INTERVAL}s...")
                await asyncio.sleep(POLL_INTERVAL)
                continue
            
            logger.info(f"[{WORKER_ID}] Found job: {job.job_id}")
            
            # 2) Marquer comme 'running' + claim
            await ScrapingJobRepo.update(job.job_id, {
                "status": "running",
                "claimed_by": WORKER_ID,
                "started_at": datetime.now(tz=ZoneInfo("UTC"))
            })
            logger.info(f"[{WORKER_ID}] Claimed job {job.job_id}")
            
            # 3) Récupérer SearchRequest + User
            search_request = await SearchRequestRepo.read(job.search_request_id)
            if not search_request:
                await ScrapingJobRepo.update(job.job_id, {
                    "status": "failed",
                    "error_message": f"SearchRequest {job.search_request_id} not found"
                })
                logger.error(f"[{WORKER_ID}] SearchRequest {job.search_request_id} not found")
                continue
            
            user = await UserRepo.read(search_request.user_id)
            if not user:
                await ScrapingJobRepo.update(job.job_id, {
                    "status": "failed",
                    "error_message": f"User {search_request.user_id} not found"
                })
                logger.error(f"[{WORKER_ID}] User {search_request.user_id} not found")
                continue
            
            # 4) Exécuter le job (run_job_once met à jour status='completed' ou 'failed')
            logger.info(f"[{WORKER_ID}] Executing job {job.job_id}")
            await asyncio.wait_for(
                run_job_once(
                    user_email=user.email,
                    job_id=job.job_id,
                    search_request=search_request
                ),
                timeout=JOB_TIMEOUT_SECONDS
            )
            logger.info(f"[{WORKER_ID}] Job {job.job_id} completed successfully")
            
        except asyncio.TimeoutError:
            logger.error(f"[{WORKER_ID}] Job timeout (>{JOB_TIMEOUT_SECONDS}s), marking as failed")
            if 'job' in locals():
                await ScrapingJobRepo.update(job.job_id, {
                    "status": "failed",
                    "error_message": f"Job timeout after {JOB_TIMEOUT_SECONDS}s"
                })
        
        except Exception as e:
            logger.exception(f"[{WORKER_ID}] Unexpected error: {e}")
            if 'job' in locals():
                retry_count = getattr(job, 'retry_count', None) or 0
                if retry_count < 3:
                    await ScrapingJobRepo.update(job.job_id, {
                        "status": "pending",
                        "retry_count": retry_count + 1,
                        "claimed_by": None
                    })
                    logger.info(f"[{WORKER_ID}] Job queued for retry (attempt {retry_count + 1}/3)")
                else:
                    await ScrapingJobRepo.update(job.job_id, {
                        "status": "failed",
                        "error_message": f"Max retries (3) exceeded: {str(e)}"
                    })
                    logger.error(f"[{WORKER_ID}] Job failed after 3 retries: {str(e)}")
            
            await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(worker_main())
