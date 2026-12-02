# api/v1/users.py
"""
User routes (profile, settings, etc.)
"""
from fastapi import APIRouter, Depends, HTTPException, status
from core.security import get_password_hash, verify_password
from domain.models import User
from storage.repo import UserRepo
from api.dependencies import get_current_user, get_admin_user, get_current_user_id
from schemas.user import UserResponse, UserUpdate, UserDelete
import logging

logger = logging.getLogger(__name__)

router = APIRouter()

@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current user profile",
)
async def get_profile(
    current_user: User = Depends(get_current_user)
):
    """
    Get the profile of the currently authenticated user.
    
    Requires authentication token.
    """
    return UserResponse(
        id=current_user.id,
        email=current_user.email,
        role=current_user.role,
        search_limit=current_user.search_limit,
        is_active=current_user.is_active
    )

@router.delete(
    "/me",
    summary="Delete user",
)
async def delete_user(
    credentials: UserDelete,
    current_user: User = Depends(get_current_user)
):
    """
    Delete own account.
    """
    if not current_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    if current_user.role == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin accounts cannot be deleted"
        )
    if not verify_password(credentials.current_password, current_user.hashed_pwd):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Incorrect password"
        )
    await UserRepo.delete(current_user.id)
    logger.info(f"User self deleted: {current_user.id}")
    return {"message": "Account deleted successfully"}

@router.patch(
    "/me",
    response_model=UserResponse,
    summary="Update user profile"
)
async def update_user(
    user_update: UserUpdate,
    current_user: User = Depends(get_current_user)
):
    """
    Update a user's information (accessible by admin or self).
    Requires current password to be provided.
    """
    if not verify_password(user_update.current_password, current_user.hashed_pwd):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Incorrect password"
        )
    
    changes = {}
    if user_update.new_email is not None:
        existing = await UserRepo.read_by_email(user_update.new_email)
        if existing and existing.id != current_user.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already in use")
        changes["email"] = user_update.new_email
    if user_update.new_password is not None:
        if len(user_update.new_password) < 8:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password must be at least 8 characters")
        changes["password"] = get_password_hash(user_update.new_password)

    await UserRepo.update(current_user.id, changes)
    logger.info(f"User updated: {current_user.id} by {current_user.id}")
    
    return await UserRepo.read(current_user.id)
