# api/router.py
"""
Main API router that aggregates all versioned routes.
"""
from fastapi import APIRouter

# Import all route modules
from api.v1 import auths, catalog, users, admin, searches, listings, queue

# Create the main API router
api_router = APIRouter(prefix="/api/v1")

# Include all route groups
api_router.include_router(
    auths.router, 
    prefix="/auth",
    tags=["auth"]
)

api_router.include_router(
    users.router, 
    prefix="/users",
    tags=["users"]
)

api_router.include_router(
    admin.router, 
    prefix="/admin",
    tags=["admin"]
)

api_router.include_router(
    queue.router,
    prefix="/queue",
    tags=["admin"]
)

api_router.include_router(
    searches.router, 
    prefix="/searches",
    tags=["searches"]
)

api_router.include_router(
    listings.router, 
    prefix="/listings",
    tags=["listings"]
)

api_router.include_router(
    catalog.router,
    prefix="/catalog",
    tags=["catalog"]
)
