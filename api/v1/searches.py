# api/v1/searches.py
"""
Searches routes
"""
from fastapi import APIRouter, Depends, HTTPException, status
from domain.models import ScrapingJob, SearchRequest, User
from schemas.search import SearchCriteria, SearchHeader, SearchRequestUpdate
from storage.repo import SearchRequestRepo, UserRepo, ScrapingJobRepo, ListingRepo, MatchReportRepo, SearchListingRepo
from api.dependencies import get_current_user_id, get_current_user, get_admin_user, get_admin_user_optional
from schemas.user import UserResponse, UserUpdate
from services.search_service import SearchService
from services.catalog_service import CatalogService
import logging

logger = logging.getLogger(__name__)

router = APIRouter()

@router.post("/", summary="Create search request with filters")
async def post_search_request(
    brand: str, 
    model: str, 
    criteria: SearchCriteria,
    user: User = Depends(get_current_user)
) -> SearchRequest:
    """
    Endpoint pour créer une recherche avec les critères spécifiés.
    Lance automatiquement le scraping job associé.
    Retourne les slugs pour chaque source de scraping.
    """
    catalog = CatalogService._load_catalog()
    brand = brand.strip().lower()
    if brand not in catalog:
        raise HTTPException(status_code=404, detail="Unsupported brand")
    
    model = model.strip().lower()
    if model not in [m["name"].lower() for m in catalog[brand]["models"]]:
        raise HTTPException(status_code=404, detail="Unsupported model for this brand")
    
    if user.search_limit <= 0:
        raise HTTPException(status_code=403, detail="Search limit reached. If you want to create a new search, please upgrade your plan.")
    
    search_request = await SearchService.create_search_request(catalog, user.id, brand, model, criteria)
    
    # Lancer le job de scraping en arrière-plan
    await SearchService.launch_search(search_request.id)
    
    # Décrémenter le search_limit de l'utilisateur
    await UserRepo.update(user.id, {"search_limit": user.search_limit - 1})

    return search_request

@router.get("/", summary="List of user's search requests")
async def get_searches_ids(
    user: User = Depends(get_current_user),
    admin: User = Depends(get_admin_user_optional)
) -> list[SearchHeader]:
    """
    Récupère toutes les requêtes de recherche.
    - User courant : ses propres recherches
    - Admin : TOUTES les recherches
    """
    # Si admin, retourner toutes les recherches
    if admin:
        search_requests = await SearchRequestRepo.read_all()
    else:
        search_requests = await SearchRequestRepo.read_many(user.id)
    
    search_headers = [SearchHeader(id=sr.id, name=sr.name, brand=sr.brand, model=sr.model, trims=sr.trims, is_active=sr.is_active) for sr in search_requests]
    return search_headers

@router.get("/{search_request_id}", summary="Read search request details")
async def get_search_request_details(
    search_request_id: str,
    user: User = Depends(get_current_user),
    admin: User = Depends(get_admin_user_optional)
) -> SearchRequest:
    """
    Récupère les détails d'une requête de recherche spécifique.
    """
    search_request = await SearchRequestRepo.read(search_request_id)
    if not search_request:
        raise HTTPException(status_code=404, detail="Search request not found")
    
    # Vérifier : propriétaire OU admin
    if search_request.user_id != user.id and not admin:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    return search_request

@router.patch("/{search_request_id}", summary="Update search request")
async def update_search_request(
    search_request_id: str,
    updated_fields: SearchRequestUpdate,
    user: User = Depends(get_current_user),
    admin: User = Depends(get_admin_user_optional)
) -> SearchRequest:
    """
    Met à jour une requête de recherche spécifique.
    Les champs non fournis conservent leur valeur actuelle.
    """
    search_request = await SearchRequestRepo.read(search_request_id)
    if not search_request:
        raise HTTPException(status_code=404, detail="Search request not found")
    
    # Vérifier : propriétaire OU admin
    if search_request.user_id != user.id and not admin:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    update_data = updated_fields.model_dump(exclude_unset=True)
    update_data["is_active"] = True  # Réactiver la search si elle était désactivée
    await SearchService.update_search_request(search_request_id, update_data)
    
    # Supprimer les liens SearchListing et rapports en bulk (2 requêtes au lieu de N×2)
    await MatchReportRepo.delete_all_for_search(search_request_id)
    await SearchListingRepo.unlink_all(search_request_id, user.id)
    logger.info(f"[UPDATE] Liens supprimés pour search={search_request_id}")

    # Relancer le job avec les nouveaux critères
    await SearchService.launch_search(search_request_id)

    return await SearchRequestRepo.read(search_request_id)

@router.patch("/{search_request_id}/deactivate", summary="Deactivate a search request")
async def deactivate_search_request(
    search_request_id: str,
    user: User = Depends(get_current_user),
    admin: User = Depends(get_admin_user_optional)
):
    """
    Désactive une requête de recherche spécifique.
    Cela arrêtera les jobs de scraping associés et empêchera les nouveaux jobs de démarrer.
    """
    search_request = await SearchRequestRepo.read(search_request_id)
    if not search_request:
        raise HTTPException(status_code=404, detail="Search request not found")
    
    # Vérifier : propriétaire OU admin
    if search_request.user_id != user.id and not admin:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    search_request.is_active = False
    await SearchRequestRepo.save(search_request)
    return {"message": "Search request deactivated successfully"}


@router.patch("/{search_request_id}/reactivate", summary="Reactivate a search request")
async def reactivate_search_request(
    search_request_id: str,
    user: User = Depends(get_current_user),
    admin: User = Depends(get_admin_user_optional)
):
    """
    Re-active une requête de recherche inactive.
    """
    search_request = await SearchRequestRepo.read(search_request_id)
    if not search_request:
        raise HTTPException(status_code=404, detail="Search request not found")
    
    # Vérifier : propriétaire OU admin
    if search_request.user_id != user.id and not admin:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Mettre à jour le champ is_active à True (avec save() et pas update() pour ne pas reset first_run_completed)
    search_request.is_active = True
    await SearchRequestRepo.save(search_request)

    return await SearchRequestRepo.read(search_request_id)

@router.delete("/{search_request_id}/delete", summary="Delete a search request")
async def delete_search_request(
    search_request_id: str,
    user: User = Depends(get_current_user),
    admin: User = Depends(get_admin_user_optional)
):
    """
    Supprime une requête de recherche spécifique et annule tous les jobs de scraping en cours.
    """
    search_request = await SearchRequestRepo.read(search_request_id)
    if not search_request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Search request {search_request_id} not found"
        )
    if search_request.user_id != user.id and not admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to delete this search request"
        )
    
    # Bloquer la suppression si un job est en cours
    jobs = await ScrapingJobRepo.read_many(search_request_id)
    active_jobs = [job for job in jobs if job.status in ["running"]]
    if active_jobs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un job de scraping est en cours. Attendez la fin du job avant de supprimer la recherche."
        )

    # Supprimer la recherche
    await SearchRequestRepo.delete(search_request_id)
    return {"message": f"Search request {search_request_id} deleted successfully"}

@router.get("/{search_request_id}/results", summary="Get search results")
async def get_search_results(
    search_request_id: str,
    user: User = Depends(get_current_user),
    admin: User = Depends(get_admin_user_optional)
) -> dict:
    """
    Récupère les résultats d'une requête de recherche spécifique.
    """
    search_request = await SearchRequestRepo.read(search_request_id)
    if not search_request:
        raise HTTPException(status_code=404, detail="Search request not found")
    
    job = await ScrapingJobRepo.read_many(search_request_id)
    running_jobs = [j for j in job if j.status in ["running"]]
    if running_jobs:
        raise HTTPException(status_code=202, detail="Search is still in progress. Please check back later.")
    pending_jobs = [j for j in job if j.status in ["pending"]]
    if pending_jobs:
        raise HTTPException(status_code=202, detail="Search will start soon. Please check back later.")
    
    # Vérifier : propriétaire OU admin
    if search_request.user_id != user.id and not admin:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    results = await SearchService.get_search_results(search_request_id)
    return results
