"""
Subscriptions router - Stripe billing endpoints.

Handles:
- Subscription offers (database-driven pricing)
- Checkout session creation (with trial)
- Customer portal access
- Subscription status
- Stripe webhooks
"""
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select

from core.config import get_settings
from core.models.user import UserProfile
from core.models.subscription_offer import SubscriptionOffer
from core.services.subscription_service import SubscriptionService
from core.utils.dependencies import CurrentUser, DBSession

settings = get_settings()
router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


# =============================================================================
# SCHEMAS
# =============================================================================

class OfferResponse(BaseModel):
    """Single subscription offer with tier and features."""
    id: str
    tier: str  # free, pro, premium, enterprise
    name: str
    description: str | None
    tagline: str | None  # "Most Popular", "Best Value"
    stripe_price_id: str
    price_amount: int  # cents
    price_currency: str
    billing_period: str
    trial_days: int
    features: list[str]  # ["unlimited_replays", "ai_insights", ...]
    limits: dict  # {"replays_per_month": 100, ...}
    is_featured: bool
    price_display: str


class OffersListResponse(BaseModel):
    """List of available subscription offers."""
    offers: list[OfferResponse]


class CheckoutRequest(BaseModel):
    """Request to create checkout session."""
    offer_id: str  # UUID of the subscription offer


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
# OFFERS ENDPOINTS
# =============================================================================

@router.get("/offers", response_model=OffersListResponse)
async def get_subscription_offers(
    session: DBSession,
) -> OffersListResponse:
    """
    Get available subscription offers.
    
    Returns active offers sorted by display order.
    Frontend should display these and pass offer_id to checkout.
    """
    result = await session.execute(
        select(SubscriptionOffer)
        .where(SubscriptionOffer.is_active == True)
        .order_by(SubscriptionOffer.sort_order)
    )
    offers = result.scalars().all()
    
    return OffersListResponse(
        offers=[
            OfferResponse(
                id=str(o.id),
                tier=o.tier,
                name=o.name,
                description=o.description,
                tagline=o.tagline,
                stripe_price_id=o.stripe_price_id,
                price_amount=o.price_amount,
                price_currency=o.price_currency,
                billing_period=o.billing_period,
                trial_days=o.trial_days,
                features=o.features or [],
                limits=o.limits or {},
                is_featured=o.is_featured,
                price_display=o.price_display,
            )
            for o in offers
        ]
    )


# =============================================================================
# CHECKOUT ENDPOINTS
# =============================================================================

@router.post("/checkout", response_model=CheckoutResponse)
async def create_checkout_session(
    request: CheckoutRequest,
    session: DBSession,
    user: CurrentUser,
) -> CheckoutResponse:
    """
    Create a Stripe Checkout session for a specific offer.
    
    Args:
        offer_id: UUID of the subscription offer to purchase
        
    The user will be redirected to Stripe's hosted checkout page.
    Trial period is defined by the offer.
    """
    # Get the offer
    try:
        offer_uuid = UUID(request.offer_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid offer_id format"
        )
    
    result = await session.execute(
        select(SubscriptionOffer).where(
            SubscriptionOffer.id == offer_uuid,
            SubscriptionOffer.is_active == True
        )
    )
    offer = result.scalar_one_or_none()
    
    if not offer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Offer not found or inactive"
        )
    
    # Get user profile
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
    
    # Create checkout session with offer's price and trial
    service = SubscriptionService(session)
    
    try:
        checkout_result = await service.create_checkout_session(
            user_profile=profile,
            email=user.get("email", ""),
            price_id=offer.stripe_price_id,
            trial_days=offer.trial_days,
            tier=offer.tier,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create checkout session: {str(e)}"
        )
    
    return CheckoutResponse(
        session_id=checkout_result["session_id"],
        checkout_url=checkout_result["checkout_url"],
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
