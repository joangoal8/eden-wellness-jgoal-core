"""
Subscriptions router - Stripe billing endpoints.

Handles:
- Checkout session creation (with 7-day trial)
- Customer portal access
- Subscription status
- Stripe webhooks
"""
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select

from core.config import get_settings
from core.models.user import UserProfile
from core.services.subscription_service import SubscriptionService
from core.utils.dependencies import CurrentUser, DBSession

settings = get_settings()
router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


# =============================================================================
# SCHEMAS
# =============================================================================

class CheckoutResponse(BaseModel):
    """Checkout session response."""
    session_id: str
    checkout_url: str


class PortalResponse(BaseModel):
    """Customer portal response."""
    portal_url: str


class SubscriptionStatusResponse(BaseModel):
    """Subscription status response."""
    status: str
    has_active_subscription: bool
    is_trial: bool
    trial_ends_at: str | None
    current_period_end: str | None
    requires_subscription: bool


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/checkout", response_model=CheckoutResponse)
async def create_checkout_session(
    session: DBSession,
    user: CurrentUser,
) -> CheckoutResponse:
    """
    Create a Stripe Checkout session with 7-day free trial.
    
    The user will be redirected to Stripe's hosted checkout page to enter
    their payment details. The trial starts immediately.
    """
    # Get or create user profile
    result = await session.execute(
        select(UserProfile).where(UserProfile.uid == user["uid"])
    )
    profile = result.scalar_one_or_none()
    
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User profile not found. Please complete registration first."
        )
    
    # Check if already subscribed
    if profile.has_active_subscription:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User already has an active subscription."
        )
    
    # Create checkout session
    service = SubscriptionService(session)
    
    try:
        result = await service.create_checkout_session(
            user_profile=profile,
            email=user.get("email", ""),
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create checkout session: {str(e)}"
        )
    
    return CheckoutResponse(
        session_id=result["session_id"],
        checkout_url=result["checkout_url"],
    )


@router.post("/portal", response_model=PortalResponse)
async def create_portal_session(
    session: DBSession,
    user: CurrentUser,
) -> PortalResponse:
    """
    Create a Stripe Customer Portal session.
    
    Users can manage their subscription, update payment method,
    view invoices, and cancel subscription.
    """
    result = await session.execute(
        select(UserProfile).where(UserProfile.uid == user["uid"])
    )
    profile = result.scalar_one_or_none()
    
    if not profile or not profile.stripe_customer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No subscription found for this user."
        )
    
    service = SubscriptionService(session)
    
    try:
        result = await service.create_portal_session(profile)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create portal session: {str(e)}"
        )
    
    return PortalResponse(portal_url=result["portal_url"])


@router.get("/status", response_model=SubscriptionStatusResponse)
async def get_subscription_status(
    session: DBSession,
    user: CurrentUser,
) -> SubscriptionStatusResponse:
    """
    Get current subscription status.
    
    Returns whether user has active subscription, is in trial,
    and when subscription/trial ends.
    """
    result = await session.execute(
        select(UserProfile).where(UserProfile.uid == user["uid"])
    )
    profile = result.scalar_one_or_none()
    
    if not profile:
        return SubscriptionStatusResponse(
            status="none",
            has_active_subscription=False,
            is_trial=False,
            trial_ends_at=None,
            current_period_end=None,
            requires_subscription=True,
        )
    
    service = SubscriptionService(session)
    status_data = await service.get_subscription_status(profile)
    
    return SubscriptionStatusResponse(
        status=status_data["status"],
        has_active_subscription=status_data["has_active_subscription"],
        is_trial=status_data["is_trial"],
        trial_ends_at=status_data["trial_ends_at"],
        current_period_end=status_data["current_period_end"],
        requires_subscription=not status_data["has_active_subscription"],
    )


# =============================================================================
# WEBHOOK HANDLER
# =============================================================================

webhook_router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@webhook_router.post("/stripe")
async def stripe_webhook(
    request: Request,
    session: DBSession,
) -> dict[str, Any]:
    """
    Stripe webhook endpoint.
    
    Handles subscription lifecycle events:
    - checkout.session.completed
    - customer.subscription.created/updated/deleted
    - invoice.payment_failed
    """
    payload = await request.body()
    signature = request.headers.get("stripe-signature", "")
    
    try:
        event = SubscriptionService.verify_webhook_signature(payload, signature)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid payload")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid signature: {str(e)}")
    
    service = SubscriptionService(session)
    result = await service.handle_webhook_event(event)
    
    return {"received": True, **result}
