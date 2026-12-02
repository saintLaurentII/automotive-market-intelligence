# app/services/search_service.py

import datetime
from typing import Optional, List
from core.security import verify_password, create_access_token
from schemas.search import SearchCriteria
from storage.repo import UserRepo, SearchRequestRepo, ScrapingJobRepo, ListingRepo, MatchReportRepo, SearchListingRepo
from core.settings import Settings
from core.exceptions import *
from core.security import *
from schemas.auth import Token
from domain.models import ScrapingJob, SearchRequest
from workers.jobs import run_job_once
import asyncio
from datetime import datetime as dt
from zoneinfo import ZoneInfo
import uuid
import logging

logger = logging.getLogger(__name__)
cfg = Settings()

class SearchService:
    @staticmethod
    async def create_search_request(catalog, user_id: int, brand: str, model: str, criteria: SearchCriteria) -> SearchRequest:
        """
        Crée une nouvelle requête de recherche pour un utilisateur donné.
        """
        brand = brand.strip()
        model = model.strip()
        
        # Valider la brand
        if brand not in catalog:
            raise HTTPException(status_code=404, detail=f"Unsupported brand: {brand}")
        
        model_data = next((m for m in catalog[brand]["models"] if m["name"].lower() == model.lower()), None)
        if not model_data:
            raise HTTPException(status_code=404, detail=f"Unsupported model: {model}")

        # Créer la SearchRequest
        search = SearchRequest(
            name=criteria.name,
            user_id=user_id,
            brand=brand,
            model=model_data["name"],
            trims=criteria.trims,
            price_max_eur=criteria.price_max_eur,
            mileage_max_km=criteria.mileage_max_km,
            year_min=criteria.year_min,
            year_max=criteria.year_max,
            horsepower_min=criteria.horsepower_min,
            horsepower_max=criteria.horsepower_max,
            gearbox=criteria.gearbox,
            color_ext=criteria.color_ext,
            color_int=criteria.color_int,
            fuel=criteria.fuel,
            countries=criteria.countries,
            must_have_text=criteria.must_have_text,
            nice_to_have=criteria.nice_to_have,
            threshold_notify=criteria.threshold_notify
        )

        await SearchRequestRepo.save(search)

        return search
    
    @staticmethod
    async def launch_search(search_request_id: str) -> dict:
        """
        Lance le processus de scraping pour une SearchRequest donnée.
        """
        # 1) Récupérer la SearchRequest en DB
        search_request = await SearchRequestRepo.read(search_request_id)
        if not search_request:
            raise Exception(f"SearchRequest non trouvé: {search_request_id}")
        if search_request.is_active == False:
            raise Exception(f"SearchRequest {search_request_id} est désactivée. Impossible de lancer le scraping.")
        
        # 2) Vérifier que l'utilisateur existe
        user = await UserRepo.read(search_request.user_id)
        if not user:
            raise Exception(f"Utilisateur non trouvé pour SearchRequest: {search_request_id}")

        # 2b) Vérifier qu'aucun job n'est déjà en cours pour cette SearchRequest
        if search_request.job_id:
            existing_job = await ScrapingJobRepo.read(search_request.job_id)
            if existing_job and existing_job.status in ("pending", "running"):
                raise Exception(
                    f"SearchRequest ({existing_job.job_id} déjà prise en compte, status={existing_job.status}). Veuillez patienter."
                )

        # 3) Créer un job de scraping
        job_id = str(uuid.uuid4())
        scraping_job = ScrapingJob(
            job_id=job_id,
            search_request_id=search_request.id,
            source = "multi-source",
            status="pending"  # ← Phase 2: job commencé en 'pending'
        )
        await ScrapingJobRepo.save(scraping_job)
        
        # 4) Mettre à jour la SearchRequest avec le job_id
        search_request.job_id = job_id
        await SearchRequestRepo.save(search_request)
        
        logger.info(f"🚀 SearchRequest {search_request.id} avec job_id {job_id} *QUEUED*")
        # 5) Worker le récupérera depuis la DB avec status='pending'
        
        return {
            "job_id": job_id,
            "search_request_id": search_request.id,
            "status": "pending",
            "message": "Scraping job queued"
        }

    @staticmethod
    async def update_search_request(
        search_request_id: str,
        update_data: dict
    ) -> SearchRequest:
        """
        Met à jour une SearchRequest existante avec de nouvelles données.
        Bloquer la mise à jour si un job est en cours
        """
        jobs = await ScrapingJobRepo.read_many(search_request_id)
        active_jobs = [job for job in jobs if job.status in ["running"]]
        if active_jobs:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Un job de scraping est en cours. Attendez la fin du job avant de modifier la recherche."
            )

        await SearchRequestRepo.update(search_request_id, update_data)

    @staticmethod
    async def get_search_results(search_request_id: str) -> dict:
        """
        Récupère les résultats d'une SearchRequest donnée.
        """
        # 1) Récupérer la SearchRequest en DB
        search_request = await SearchRequestRepo.read(search_request_id)
        if not search_request:
            raise Exception(f"SearchRequest non trouvé: {search_request_id}")

        # 2) Vérifier que l'utilisateur existe
        user = await UserRepo.read(search_request.user_id)
        if not user:
            raise Exception(f"Utilisateur non trouvé pour SearchRequest: {search_request_id}")
        
        # 3) Récupérer le job de scraping associé
        job = await ScrapingJobRepo.read(search_request.job_id)
        if not job:
            raise Exception(f"ScrapingJob non trouvé pour SearchRequest: {search_request_id}")
        
        # 4) Récupérer listings + match_reports en une seule requête JOIN
        _LISTING_FIELDS = [
            "ad_id", "title", "source", "href", "image_url", "brand", "model",
            "trims", "price_eur", "mileage_km", "year", "horse_power_ch", "gearbox",
            "color_ext", "color_int", "energy", "location", "pub_date", "description",
            "is_pro", "company_name", "first_seen", "last_seen", "is_active", "inactive_at"
        ]
        rows = await SearchListingRepo.read_results_for_search(search_request_id, search_request.user_id)

        # 5) Construire les résultats
        results = [
            {
                "listing": {k: row[k] for k in _LISTING_FIELDS},
                "match_report": {
                    "score": row["score"],
                    "explanation": row["explanation"],
                    "market_context": row["market_context"],
                    "extracted": row["extracted"],
                }
            }
            for row in rows
        ]
        
        # 6) Retourner les résultats avec le statut du job
        return {
            "job_id": job.job_id,
            "search_request_id": search_request.id,
            "status": job.status,
            "total_listings": len(results),
            "market_tension": search_request.market_tension,
            "results": results
        }
    
    @staticmethod
    async def run_scheduled_searches() -> dict:
        """
        Relance périodiquement les SearchRequests actives.
        Vérifie si assez de temps a passé depuis le dernier scraping.
        Utilisé par le scheduler.
        """
        logger.info("🔄 Scheduler: Vérification des searches actives...")
        
        searches = await SearchRequestRepo.read_many_active()
        count_launched = 0
        count_skipped = 0
        
        for search in searches:
            if not search.is_active:
                continue
            
            # Récupérer le dernier job pour cette search
            # On suppose qu'il y a toujours un job_id assigné
            last_job = await ScrapingJobRepo.read(search.job_id)
            
            should_reschedule = False
            
            # Si pas de job trouvé, relancer la search
            if last_job is None:
                should_reschedule = True
            elif last_job.status in ["pending", "running"]:
                # Job en cours → ne pas relancer
                should_reschedule = False
            elif last_job.status == "completed":
                # Vérifier si assez de temps a passé depuis la dernière scrape
                now = dt.now(tz=ZoneInfo("UTC"))
                
                # Convertir completed_at en datetime si c'est une string
                if isinstance(last_job.completed_at, str):
                    last_scraped = dt.fromisoformat(last_job.completed_at)
                else:
                    last_scraped = last_job.completed_at
                
                elapsed_minutes = (now - last_scraped).total_seconds() / 60
                
                if elapsed_minutes >= cfg.SEARCH_RESCHEDULE_INTERVAL_MINUTES:
                    should_reschedule = True
            elif last_job.status == "failed":
                # Job échoué → relancer
                should_reschedule = True
            
            if should_reschedule:
                try:
                    logger.info(f"🚀 Relance search {search.id} pour user {search.user_id}")
                    await SearchService.launch_search(search.id)
                    count_launched += 1
                except Exception as e:
                    logger.error(f"❌ Erreur relance search {search.id}: {e}", exc_info=True)
            else:
                count_skipped += 1
        
        logger.info(f"✅ Scheduler: {count_launched} searches lancées, {count_skipped} ignorées")
        
        return {
            "searches_launched": count_launched,
            "searches_skipped": count_skipped
        }
