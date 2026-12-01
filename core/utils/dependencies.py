"""
FastAPI dependencies for authentication and database access.
"""
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_session
from core.models.user import UserProfile
from core.services.auth import firebase_auth


async def get_current_user(request: Request) -> dict[str, Any]:
    """
    Get the current authenticated user from Firebase token.
    
    Raises HTTPException 401 if not authenticated.
    """
    user = firebase_auth.authenticate(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def get_optional_user(request: Request) -> dict[str, Any] | None:
    """
    Get the current user if authenticated, None otherwise.
    
    Use this for endpoints that work both with and without auth.
    """
    return firebase_auth.authenticate(request)


# Type aliases for cleaner route signatures
CurrentUser = Annotated[dict[str, Any], Depends(get_current_user)]
OptionalUser = Annotated[dict[str, Any] | None, Depends(get_optional_user)]
DBSession = Annotated[AsyncSession, Depends(get_session)]


async def get_registered_profile(session: DBSession, user: CurrentUser) -> UserProfile:
    """
    Get the Eden profile of the current user.

    Raises HTTPException 404 if the user has not registered yet.
    """
    profile = await session.get(UserProfile, user["uid"])
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found. Please register first via POST /api/auth/register",
        )
    return profile


RegisteredProfile = Annotated[UserProfile, Depends(get_registered_profile)]
