"""
Subscription middleware - Enforce active subscription for protected routes.

Protected routes require an active subscription (trialing or active).
Unprotected routes can be accessed without a subscription.
"""
from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
from sqlalchemy import select

from core.models.user import UserProfile


# Routes that DON'T require subscription
UNPROTECTED_PREFIXES = [
    "/api/auth",
    "/api/subscriptions",
    "/api/webhooks",
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/",
]


class SubscriptionMiddleware(BaseHTTPMiddleware):
    """
    Middleware to check subscription status on protected routes.
    
    If user is authenticated but doesn't have an active subscription,
    returns 402 Payment Required.
    """
    
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        
        # Skip unprotected routes
        for prefix in UNPROTECTED_PREFIXES:
            if path.startswith(prefix) or path == prefix.rstrip("/"):
                return await call_next(request)
        
        # Skip OPTIONS requests (CORS preflight)
        if request.method == "OPTIONS":
            return await call_next(request)
        
        # Get user from request state (set by auth middleware)
        user = getattr(request.state, "user", None)
        
        # If no user, let the auth dependency handle it
        if not user:
            return await call_next(request)
        
        # Check subscription status
        db_session = getattr(request.state, "db_session", None)
        
        if db_session:
            result = await db_session.execute(
                select(UserProfile).where(UserProfile.uid == user.get("uid"))
            )
            profile = result.scalar_one_or_none()
            
            if profile and not profile.has_active_subscription:
                raise HTTPException(
                    status_code=status.HTTP_402_PAYMENT_REQUIRED,
                    detail={
                        "error": "subscription_required",
                        "message": "An active subscription is required to access this feature.",
                        "subscription_status": profile.subscription_status,
                        "redirect_url": "/subscriptions/checkout",
                    }
                )
        
        return await call_next(request)


def require_subscription(current_user: dict, user_profile: UserProfile) -> None:
    """
    Dependency function to require active subscription.
    
    Use in route definitions:
        @router.get("/protected")
        async def protected_route(
            user: CurrentUser,
            profile: UserProfile = Depends(get_user_profile),
        ):
            require_subscription(user, profile)
            # ... rest of handler
    """
    if not user_profile:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={
                "error": "subscription_required",
                "message": "Please complete registration and subscribe.",
            }
        )
    
    if not user_profile.has_active_subscription:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={
                "error": "subscription_required",
                "message": "An active subscription is required.",
                "subscription_status": user_profile.subscription_status,
            }
        )
