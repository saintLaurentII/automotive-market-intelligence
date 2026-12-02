"""
FastAPI dependencies for authentication and authorization.
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from core.security import verify_access_token
from storage.repo import UserRepo
from domain.models import User
from core.exceptions import InvalidTokenException
import logging

logger = logging.getLogger(__name__)

security = HTTPBearer()


# ============== Token Verification ==============

async def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> str:
    """
    Extrait et valide le user_id depuis le token JWT.
    
    Returns:
        user_id: L'ID de l'utilisateur depuis le token
        
    Raises:
        HTTPException: Si le token est invalide
    """
    token = credentials.credentials
    
    try:
        user_id = int(verify_access_token(token))
        
        if user_id is None:
            raise ValueError("Invalid token payload")
        
        return user_id
        
    except Exception as e:
        logger.error(f"Token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ============== Database User ==============

async def get_current_user(
    user_id: str = Depends(get_current_user_id)
) -> User:
    """
    Récupère l'utilisateur complet depuis la DB.
    
    Usage dans une route:
        @router.get("/profile")
        async def get_profile(current_user: User = Depends(get_current_user)):
            return {"email": current_user.email}
    
    Returns:
        User: L'objet utilisateur
        
    Raises:
        HTTPException: Si l'utilisateur n'existe pas ou est inactif
    """
    try:
        user = await UserRepo.read(int(user_id))
        
        if not user:
            logger.warning(f"User not found: {user_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )
        
        if not user.is_active:
            logger.warning(f"User disabled: {user_id}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account is disabled"
            )

        return user
        
    except ValueError:
        logger.error(f"Invalid user_id format: {user_id}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token format"
        )


# ============== Role-based Access ==============

async def get_admin_user(
    current_user: User = Depends(get_current_user)
) -> User:
    """
    Dépendance pour les routes admin only.
    
    Usage:
        @router.delete("/users/{user_id}")
        async def delete_user(
            user_id: int,
            admin: User = Depends(get_admin_user)
        ):
            ...
    """
    if current_user.role != "admin":
        logger.warning(f"Unauthorized admin access attempt: {current_user.id}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    return current_user


async def get_admin_user_optional(
    current_user: User = Depends(get_current_user)
) -> User:
    """
    Dépendance optionnelle : retourne l'utilisateur seulement s'il est admin, sinon None.
    Utile pour les routes qui ont un comportement différent pour les admins.
    
    Usage:
        @router.get("/search")
        async def get_searches(
            user_id: int = Depends(get_current_user),
            admin: User = Depends(get_admin_user_optional)
        ):
            if admin:
                # Admin voit TOUT
            else:
                # User voit juste ses recherches
    """
    if current_user.role == "admin":
        return current_user
    return None

