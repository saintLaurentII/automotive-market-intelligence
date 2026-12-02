"""
Main entry point FastAPI application.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import os
from pathlib import Path
import logging
from core.settings import Settings
from storage.db import DB
from api.router import api_router
from workers.scheduler import start_scheduler, stop_scheduler

# Configuration
cfg = Settings()
logging_level = getattr(logging, cfg.LOG_LEVEL.upper())

# Configure logging
logging.basicConfig(
    level=logging_level,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.CRITICAL)  # Réduire le niveau de log de httpx
logging.getLogger("asyncio").setLevel(logging.CRITICAL)  # Réduire le niveau de log de aiosqlite

# ============== Lifecycle Management ==============

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Gère le cycle de vie de l'application.
    - startup: Initialise la DB et le scheduler
    - shutdown: Ferme la DB et le scheduler
    """
    # Startup
    logger.info("🚀 Starting application...")

    if cfg.DB_BACKEND == "sqlite":
        # SQLite : cleanup optionnel + init si le fichier n'existe pas encore
        if cfg.CLEANUP_DB_ON_START:
            db_path = Path(cfg.DB_PATH)
            if db_path.exists():
                db_path.unlink()
                (db_path.parent / f"{db_path.name}-shm").unlink(missing_ok=True)
                (db_path.parent / f"{db_path.name}-wal").unlink(missing_ok=True)
                logger.info(f"DEV - Removed DB and WAL files {db_path}")

        if not os.path.exists(cfg.DB_PATH):
            async with DB(cfg) as db:
                logger.info("📝 Initializing database schema...")
                await db.init_schema(cfg.SCHEMA_PATH)
                logger.info("✅ Database schema initialized")
        else:
            logger.info("✅ Database already exists, skipping schema initialization")
    else:
        # PostgreSQL : init_schema est idempotente (CREATE TABLE IF NOT EXISTS)
        async with DB(cfg) as db:
            logger.info("📝 Initializing database schema...")
            await db.init_schema(cfg.SCHEMA_PATH)
            logger.info("✅ Database schema initialized")

    # Démarrer le scheduler
    start_scheduler()
        
    yield  # L'app tourne ici
    
    # Shutdown
    logger.info("🛑 Shutting down application...")
    stop_scheduler()


# ============== Application Creation ==============

app = FastAPI(
    title="Automotive Market Intelligence",
    description="Experimental automotive market monitoring and decision support",
    version="1.0.0",
    lifespan=lifespan  # Gère le cycle de vie
)


# ============== Middleware ==============

# CORS (Cross-Origin Resource Sharing)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",   # Vite dev server
        "http://localhost:4173",   # Vite preview
        cfg.FRONTEND_URL,
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============== API Routes ==============

app.include_router(api_router)


# ============== Health Check ==============

@app.get("/health", tags=["health"])
async def health_check():
    """Endpoint de vérification de santé de l'application"""
    return {
        "status": "healthy",
        "version": app.version
    }


if __name__ == "__main__":
    import uvicorn
    
    # Mode développement
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )

