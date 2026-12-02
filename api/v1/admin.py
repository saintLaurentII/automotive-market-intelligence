# api/v1/users.py
"""
User routes (profile, settings, etc.)
"""
from fastapi import APIRouter, Depends, HTTPException, status
from core.security import get_password_hash
from domain.models import User
from storage.repo import UserRepo
from api.dependencies import get_current_user, get_admin_user, get_current_user_id
from schemas.user import UserResponse, UserUpdateAdmin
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


@router.get(
    "/by-id/{user_id}",
    response_model=UserResponse,
    summary="Get user by ID",
)
async def get_user(
    user_id: int,
    admin: User = Depends(get_admin_user)
):
    """
    Get a user's information (accessible by admin or self).
    """
    user = await UserRepo.read(user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    # return UserResponse(
    #     id=user.id,
    #     email=user.email,
    #     role=user.role,
    #     search_limit=user.search_limit,
    #     is_active=user.is_active
    # )
    return UserResponse.model_validate(user)

@router.get(
"/by-email/{user_email}",
response_model=UserResponse,
summary="Get user by email",
)
async def get_user(
user_email: str,
admin: User = Depends(get_admin_user)
):
    """
    Get a user's information (accessible by admin or self).
    """
    user = await UserRepo.read_by_email(user_email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    return UserResponse.model_validate(user)

@router.delete(
    "/{user_id}",
    summary="Delete user",
)
async def delete_user(
    user_id: int,
    admin: User = Depends(get_admin_user)  # Admin only
):
    """
    Delete a user account (admin only).
    """
    if admin.id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admin cannot delete their own account"
        )
    user = await UserRepo.read(user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    await UserRepo.delete(user_id)
    logger.info(f"User deleted: {user_id} by admin {admin.id}")
    
    return {"message": "User deleted successfully"}

@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    summary="Update user profile"
)
async def update_user(
    user_id: int,
    user_update: UserUpdateAdmin,
    admin: User = Depends(get_admin_user)  # Admin only
):
    """
    Update a user's information (accessible by admin).
    """
    # Vérifier les permissions
    user = await UserRepo.read(user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    await UserRepo.update(user.id, user_update.model_dump(exclude_unset=True))
    logger.info(f"User updated: {user_id} by admin {admin.id}")
    
    return await UserRepo.read(user_id)
