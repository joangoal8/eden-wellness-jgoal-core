"""
FastAPI dependencies for authentication and database access.
"""
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_session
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
