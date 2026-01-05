"""Authentication request/response schemas."""
from pydantic import BaseModel


class UserRegistrationRequest(BaseModel):
    """Request to register/create user profile after Firebase auth."""
    display_name: str | None = None
    showdown_username: str | None = None
    region: str | None = None


class UserProfileResponse(BaseModel):
    """User profile response."""
    uid: str
    email: str | None = None
    display_name: str | None = None
    showdown_username: str | None = None
    region: str | None = None
    email_verified: bool = False
    is_new_user: bool = False
    
    class Config:
        from_attributes = True


class UserProfileUpdateRequest(BaseModel):
    """Request to update user profile."""
    display_name: str | None = None
    showdown_username: str | None = None
    region: str | None = None


class EmailVerificationStatus(BaseModel):
    """Email verification status response."""
    email: str | None = None
    email_verified: bool = False
    message: str


class AuthVerifyResponse(BaseModel):
    """Token verification response."""
    authenticated: bool
    uid: str
    email: str | None = None
    email_verified: bool = False
