# app/services/catalog_service.py

import datetime
from typing import Optional

import yaml
from core.security import verify_password, create_access_token
from schemas.search import SearchCriteria
from storage.repo import UserRepo, SearchRequestRepo
from core.settings import Settings
from core.exceptions import *
from core.security import *
from schemas.auth import Token
from domain.models import SearchRequest
from fastapi import HTTPException



class CatalogService:

    # Helper function pour charger le catalogue (YAML cache pour prod)
    def _load_catalog():
        """Charge le catalogue depuis le fichier YAML."""
        with open('storage/catalog.yaml', 'r', encoding='utf-8') as file:
            return yaml.safe_load(file)
        
    