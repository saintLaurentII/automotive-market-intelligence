# api/v1/queue.py
"""
Routes for monitoring job queue and workers.
"""
from fastapi import APIRouter, Depends, HTTPException
from api.dependencies import get_admin_user
from storage.repo import ScrapingJobRepo
from domain.models import User

router = APIRouter()


@router.get("/status", tags=["admin"])
async def queue_status(admin: User = Depends(get_admin_user)):
    """Statistiques de la queue en temps réel"""
    try:
        pending = await ScrapingJobRepo.count_by_status("pending")
        running = await ScrapingJobRepo.count_by_status("running")
        completed_24h = await ScrapingJobRepo.count_recent("completed", hours=24)
        failed_24h = await ScrapingJobRepo.count_recent("failed", hours=24)
        
        success_rate = 0
        if (completed_24h + failed_24h) > 0:
            success_rate = completed_24h / (completed_24h + failed_24h)
        
        return {
            "queue": {
                "pending": pending,
                "running": running,
            },
            "performance_24h": {
                "completed": completed_24h,
                "failed": failed_24h,
                "success_rate": success_rate
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching queue status: {str(e)}")


@router.get("/workers", tags=["admin"])
async def workers_status(admin: User = Depends(get_admin_user)):
    """Statut des workers actifs"""
    try:
        running_jobs = await ScrapingJobRepo.find_by_status("running")
        
        workers = {}
        for job in running_jobs:
            worker_id = getattr(job, 'claimed_by', None) or "unknown"
            if worker_id not in workers:
                workers[worker_id] = []
            workers[worker_id].append({
                "job_id": job.job_id,
                "search_request_id": job.search_request_id,
                "started_at": job.started_at
            })
        
        return {"workers": workers}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching workers status: {str(e)}")
