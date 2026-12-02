# api/v1/auths.py
"""
Authentication routes (register, login, etc.)
"""
from fastapi import APIRouter, Depends, HTTPException, status
from schemas.auth import Token
from schemas.user import UserCreate, UserLogin
from services.auth_service import AuthService
from core.exceptions import (
    UserNotFoundException,
    UserAlreadyExistsException,
    InvalidPasswordException,
    InactiveUserException
)
import logging

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/register",
    response_model=Token,
    summary="Register a new user",
    responses={
        400: {"description": "User already exists or invalid data"},
    }
)
async def register(user_create: UserCreate):
    """
    Register a new user account.
    
    - **email**: User email address
    - **password**: User password
    """
    try:
        token = await AuthService.register(user_create.email, user_create.password)
        return token
        
    except UserAlreadyExistsException:
        logger.error(f"Registration failed: user already exists")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User already exists"
        )
    except Exception as e:
        logger.error(f"Registration error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registration failed"
        )


@router.post(
    "/login",
    response_model=Token,
    summary="User login",
    responses={
        401: {"description": "Invalid credentials"},
        403: {"description": "Account disabled"},
    }
)
async def login(user_login: UserLogin):
    """
    Login with email and password.
    
    Returns a JWT token for subsequent requests.
    """
    try:
        token = await AuthService.login(user_login.email, user_login.password)
        logger.info(f"User logged in: {user_login.email}")
        return token
        
    except UserNotFoundException:
        logger.warning(f"Login failed - user not found: {user_login.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    except InvalidPasswordException:
        logger.warning(f"Login failed - invalid password: {user_login.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    except InactiveUserException:
        logger.warning(f"Login failed - account disabled: {user_login.email}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled. Please contact support."
        )
        
    except Exception as e:
        logger.error(f"Login error for {user_login.email}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Login failed"
        )
    
@router.post("/admin/setup", response_model=Token)
async def setup_admin(user_create: UserCreate, setup_token: str):
    """
    Endpoint pour créer le premier admin.
    Nécessite un setup_token valide (à stocker en variable d'environnement).
    """
    try:
        return await AuthService.setup_admin(user_create.email, user_create.password, setup_token)
    except InvalidPasswordException:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid setup token")
    except UserAlreadyExistsException:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User already exists")