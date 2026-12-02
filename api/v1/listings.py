# api/v1/listings.py
"""
Listings routes
"""
from fastapi import APIRouter, Depends, HTTPException, status
from domain.models import User
from storage.repo import UserRepo
from api.dependencies import get_current_user, get_admin_user
from schemas.user import UserResponse, UserUpdate
import logging

logger = logging.getLogger(__name__)

router = APIRouter()