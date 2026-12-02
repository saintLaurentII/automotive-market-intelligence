# api/v1/catalog.py
"""
Catalog choices routes
"""
from fastapi import APIRouter, HTTPException
import logging
from services.catalog_service import CatalogService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/brands", summary="Get catalog of available car models")
async def get_brand_from_catalog() -> list[str]:
    """ Endpoint pour récupérer le catalogue des modèles de voitures disponibles. """
    catalog = CatalogService._load_catalog()
    return list(catalog.keys())

@router.get("/brands/{brand}/models", summary="Get models for a specific brand")
async def get_models_for_brand(brand: str) -> list[str]: 
    """ Endpoint pour récupérer les modèles disponibles pour une marque donnée. """
    catalog = CatalogService._load_catalog()
    brand = brand.strip()
    if brand not in catalog:
        raise HTTPException(status_code=404, detail="Unsupported brand")
    return [m["name"] for m in catalog[brand]["models"]]

