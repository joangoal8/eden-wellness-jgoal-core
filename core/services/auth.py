"""
Firebase Authentication service.
Verifies Bearer tokens from Firebase Auth.
"""
import logging
from typing import Any

from firebase_admin import auth, credentials, initialize_app
from fastapi import Request, HTTPException, status

from core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# Initialize Firebase Admin SDK
_firebase_initialized = False


def init_firebase():
    """Initialize Firebase Admin SDK if not already initialized."""
    global _firebase_initialized
    if _firebase_initialized:
        return
    
    import os
    
    # Try multiple paths for the service account file
    # 1. Explicit path from settings
    # 2. Docker path (/core/config/)
    # 3. Relative path (core/config/)
    possible_paths = []
    
    if settings.firebase_service_account_path:
        possible_paths.append(settings.firebase_service_account_path)
    
    # Docker paths
    possible_paths.extend([
        "/core/config/firebase_admin_auth.json",
        "/core/config/goalytics-service-account.json",
    ])
    
    # Local/relative paths
    possible_paths.extend([
        "core/config/firebase_admin_auth.json",
        "core/config/goalytics-service-account.json",
        "./core/config/firebase_admin_auth.json",
    ])
    
    try:
        # Find first existing service account file
        service_account_path = None
        for path in possible_paths:
            if path and os.path.exists(path):
                service_account_path = path
                logger.info(f"Found Firebase service account at: {path}")
                break
        
        if service_account_path:
            cred = credentials.Certificate(service_account_path)
            initialize_app(cred)
        else:
            # Use Application Default Credentials or environment variable
            logger.info("No service account file found, using default credentials")
            initialize_app()
        
        _firebase_initialized = True
        logger.info("Firebase Admin SDK initialized successfully")
    except Exception as e:
        logger.warning(f"Firebase initialization failed: {e}")
        logger.warning("Firebase auth will not work until properly configured")


class FirebaseAuthService:
    """
    Service for handling Firebase authentication.
    
    Verifies Firebase ID tokens from Authorization headers
    and extracts user information.
    """
    
    def __init__(self):
        """Initialize the Firebase auth service."""
        init_firebase()
    
    def extract_token(self, request: Request) -> str | None:
        """
        Extract the Bearer token from the Authorization header.
        
        Args:
            request: FastAPI request object
            
        Returns:
            Token string if found, None otherwise
        """
        authorization = request.headers.get("Authorization", "")
        
        if authorization.startswith("Bearer "):
            parts = authorization.split("Bearer ", 1)
            if len(parts) == 2:
                return parts[1].strip()
        
        return None
    
    def extract_token_from_header(self, authorization_header: str) -> str | None:
        """
        Extract Bearer token from authorization header string.
        
        Args:
            authorization_header: Full authorization header string
            
        Returns:
            Token string if found, None otherwise
        """
        if authorization_header.startswith("Bearer "):
            parts = authorization_header.split("Bearer ", 1)
            if len(parts) == 2:
                return parts[1].strip()
        return None
    
    def verify_token(self, token: str) -> dict[str, Any] | None:
        """
        Verify a Firebase ID token and return user information.
        
        Args:
            token: Firebase ID token
            
        Returns:
            User information dictionary if valid, None otherwise
        """
        if not token:
            return None
        
        try:
            decoded = auth.verify_id_token(token)
            return {
                "uid": decoded["uid"],
                "email": decoded.get("email"),
                "name": decoded.get("name"),
                "picture": decoded.get("picture"),
                "email_verified": decoded.get("email_verified", False),
            }
        except auth.InvalidIdTokenError:
            logger.warning("Invalid Firebase ID token")
            return None
        except auth.ExpiredIdTokenError:
            logger.warning("Expired Firebase ID token")
            return None
        except Exception as e:
            logger.error(f"Error verifying Firebase token: {e}")
            return None
    
    def authenticate(self, request: Request) -> dict[str, Any] | None:
        """
        Authenticate user from request headers.
        
        Args:
            request: FastAPI request object
            
        Returns:
            User information if authenticated, None otherwise
        """
        token = self.extract_token(request)
        if not token:
            return None
        return self.verify_token(token)
    
    def authenticate_from_header(self, authorization_header: str) -> dict[str, Any] | None:
        """
        Authenticate user from authorization header string.
        
        Args:
            authorization_header: Full authorization header string
            
        Returns:
            User information if authenticated, None otherwise
        """
        token = self.extract_token_from_header(authorization_header)
        if not token:
            return None
        return self.verify_token(token)
    
    def require_auth(self, request: Request) -> dict[str, Any]:
        """
        Require authentication for a request.
        
        Args:
            request: FastAPI request object
            
        Returns:
            User information if authenticated
            
        Raises:
            HTTPException: If user is not authenticated
        """
        user = self.authenticate(request)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user
    
    def get_user_by_uid(self, uid: str) -> dict[str, Any] | None:
        """
        Get user information by UID from Firebase Auth.
        
        Args:
            uid: Firebase user ID
            
        Returns:
            User information if found, None otherwise
        """
        try:
            user = auth.get_user(uid)
            return {
                "uid": user.uid,
                "email": user.email,
                "display_name": user.display_name,
                "photo_url": user.photo_url,
                "disabled": user.disabled,
                "email_verified": user.email_verified,
            }
        except auth.UserNotFoundError:
            logger.warning(f"User not found: {uid}")
            return None
        except Exception as e:
            logger.error(f"Error getting user {uid}: {e}")
            return None

    def delete_user(self, uid: str) -> None:
        """
        Delete a user from Firebase Auth. Already-deleted users are ignored.

        Raises:
            Exception: If Firebase rejects the deletion
        """
        try:
            auth.delete_user(uid)
        except auth.UserNotFoundError:
            logger.info(f"Firebase user already deleted: {uid}")


# Default instance
firebase_auth = FirebaseAuthService()


# Convenience functions
def get_user_auth(request: Request) -> dict[str, Any] | None:
    """Authenticate user from request."""
    return firebase_auth.authenticate(request)


def require_auth(request: Request) -> dict[str, Any]:
    """Require authentication, raise HTTPException if not authenticated."""
    return firebase_auth.require_auth(request)


def get_user_auth_by_token(token: str) -> dict[str, Any] | None:
    """Verify token and get user info."""
    return firebase_auth.verify_token(token)


def get_user_auth_by_authorization_header(authorization_header: str) -> dict[str, Any] | None:
    """Authenticate from authorization header string."""
    return firebase_auth.authenticate_from_header(authorization_header)


def get_user_by_uid(uid: str) -> dict[str, Any] | None:
    """Get user info by Firebase UID."""
    return firebase_auth.get_user_by_uid(uid)


def delete_firebase_user(uid: str) -> None:
    """Delete a Firebase Auth user by UID."""
    firebase_auth.delete_user(uid)
