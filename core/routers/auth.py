"""
Auth router - User registration and profile management.

Firebase handles authentication. This handles:
1. User profile creation/registration after Firebase auth
2. Email verification checks for email+password auth
3. Profile updates
"""
from datetime import datetime
from typing import Any
from zoneinfo import available_timezones

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from core.models.user import UserProfile
from core.models.wellness import WellnessProfile
from core.services.auth import firebase_auth, get_user_by_uid
from core.utils.dependencies import CurrentUser, DBSession

router = APIRouter(prefix="/api/auth", tags=["auth"])


LocaleCode = Field(default=None, pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$", examples=["es-ES"])


class UserRegistrationRequest(BaseModel):
    """Request to register/create user profile after Firebase auth."""
    display_name: str | None = None
    region: str | None = None
    timezone: str | None = Field(default=None, examples=["Europe/Madrid"])
    locale: str | None = LocaleCode

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value: str | None) -> str | None:
        if value is not None and value not in available_timezones():
            raise ValueError("timezone must be an IANA name, e.g. Europe/Madrid")
        return value


class UserProfileResponse(BaseModel):
    """User profile response."""
    uid: str
    email: str | None = None
    display_name: str | None = None
    region: str | None = None
    timezone: str | None = None
    locale: str | None = None
    email_verified: bool = False
    is_new_user: bool = False
    onboarded: bool = False  # Wellness questionnaire completed


class UserProfileUpdateRequest(UserRegistrationRequest):
    """Request to update user profile. Only provided fields change."""


@router.post("/register", response_model=UserProfileResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    request: UserRegistrationRequest,
    session: DBSession,
    user: CurrentUser,
) -> UserProfileResponse:
    """
    Register a new user profile after Firebase authentication.
    
    This endpoint should be called after the user authenticates with Firebase
    (via Google, email+password, passwordless, etc.) to create their profile
    in our database.
    
    For email+password auth, the email MUST be verified before registration.
    Social login (Google) and passwordless are automatically verified.
    
    Returns:
        UserProfileResponse with the created profile
        
    Raises:
        400: If email is not verified (for email+password auth)
        409: If user profile already exists
    """
    # Check if email is verified (critical for email+password auth)
    # Social logins and passwordless are auto-verified by Firebase
    if not user.get("email_verified", False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email must be verified before registration. Please verify your email first."
        )
    
    # Check if user profile already exists
    existing = await session.execute(
        select(UserProfile).where(UserProfile.uid == user["uid"])
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User profile already exists. Use PATCH /api/auth/profile to update."
        )
    
    # Create new user profile
    profile = UserProfile(
        uid=user["uid"],
        display_name=request.display_name or user.get("name"),
        region=request.region,
        timezone=request.timezone,
        locale=request.locale,
    )
    
    session.add(profile)
    await session.commit()
    await session.refresh(profile)
    
    return UserProfileResponse(
        uid=profile.uid,
        email=user.get("email"),
        display_name=profile.display_name,
        region=profile.region,
        timezone=profile.timezone,
        locale=profile.locale,
        email_verified=True,
        is_new_user=True,
    )


@router.get("/me", response_model=UserProfileResponse)
async def get_current_user_profile(
    session: DBSession,
    user: CurrentUser,
) -> UserProfileResponse:
    """
    Get the current authenticated user's profile.
    
    `is_new_user=True` means registration is still incomplete.
    """
    # Get profile from database
    result = await session.execute(
        select(UserProfile).where(UserProfile.uid == user["uid"])
    )
    profile = result.scalar_one_or_none()
    
    if profile:
        return UserProfileResponse(
            uid=profile.uid,
            email=user.get("email"),
            display_name=profile.display_name,
            region=profile.region,
            timezone=profile.timezone,
            locale=profile.locale,
            email_verified=user.get("email_verified", False),
            is_new_user=False,
            onboarded=await session.get(WellnessProfile, profile.uid) is not None,
        )
    
    # User authenticated but no profile yet
    return UserProfileResponse(
        uid=user["uid"],
        email=user.get("email"),
        display_name=user.get("name"),
        region=None,
        email_verified=user.get("email_verified", False),
        is_new_user=True,  # Frontend should redirect to complete registration
    )


@router.patch("/profile", response_model=UserProfileResponse)
async def update_profile(
    request: UserProfileUpdateRequest,
    session: DBSession,
    user: CurrentUser,
) -> UserProfileResponse:
    """
    Update the current user's profile.
    
    Only updates fields that are provided in the request.
    """
    result = await session.execute(
        select(UserProfile).where(UserProfile.uid == user["uid"])
    )
    profile = result.scalar_one_or_none()
    
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found. Please register first via POST /api/auth/register"
        )
    
    # Update only provided fields
    for field, value in request.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)
    profile.updated_at = datetime.utcnow()
    
    await session.commit()
    await session.refresh(profile)
    
    return UserProfileResponse(
        uid=profile.uid,
        email=user.get("email"),
        display_name=profile.display_name,
        region=profile.region,
        timezone=profile.timezone,
        locale=profile.locale,
        email_verified=user.get("email_verified", False),
        is_new_user=False,
        onboarded=await session.get(WellnessProfile, profile.uid) is not None,
    )


@router.get("/verify")
async def verify_token(user: CurrentUser) -> dict[str, Any]:
    """
    Verify the current token is valid.
    
    Returns authentication status and email verification state.
    Useful for frontend to check auth status and whether email
    needs verification.
    """
    return {
        "authenticated": True,
        "uid": user["uid"],
        "email": user.get("email"),
        "email_verified": user.get("email_verified", False),
    }


@router.get("/check-email-verified")
async def check_email_verified(user: CurrentUser) -> dict[str, Any]:
    """
    Check if the user's email is verified.
    
    Used by frontend to gate access to features that require
    verified email (e.g., full registration, posting content).
    """
    email_verified = user.get("email_verified", False)
    
    return {
        "email": user.get("email"),
        "email_verified": email_verified,
        "message": "Email is verified" if email_verified else "Please verify your email to continue"
    }
