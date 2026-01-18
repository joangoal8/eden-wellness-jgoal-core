"""
Subscription Service - Stripe billing integration.

Handles:
- Customer creation
- Checkout sessions with trial
- Customer portal
- Webhook processing
- Subscription status checks
"""
import stripe
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.models.user import UserProfile
from core.models.subscription_offer import SubscriptionOffer

settings = get_settings()

# Initialize Stripe
stripe.api_key = settings.stripe_secret_key


class SubscriptionService:
    """Service for managing Stripe subscriptions."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    # -------------------------------------------------------------------------
    # CUSTOMER MANAGEMENT
    # -------------------------------------------------------------------------
    
    async def get_or_create_customer(self, user_profile: UserProfile, email: str) -> str:
        """Get existing Stripe customer or create a new one."""
        if user_profile.stripe_customer_id:
            return user_profile.stripe_customer_id
        
        # Create new Stripe customer
        customer = stripe.Customer.create(
            email=email,
            metadata={
                "firebase_uid": user_profile.uid,
            }
        )
        
        # Save customer ID
        user_profile.stripe_customer_id = customer.id
        user_profile.updated_at = datetime.utcnow()
        await self.session.commit()
        
        return customer.id
    
    # -------------------------------------------------------------------------
    # CHECKOUT
    # -------------------------------------------------------------------------
    
    async def create_checkout_session(
        self,
        user_profile: UserProfile,
        email: str,
        price_id: str | None = None,
        trial_days: int | None = None,
        tier: str = "pro",
        success_url: str | None = None,
        cancel_url: str | None = None,
    ) -> dict[str, str]:
        """
        Create a Stripe Checkout session with trial period.
        
        Args:
            user_profile: User to create checkout for
            email: User's email
            price_id: Stripe price ID (from offer or settings fallback)
            trial_days: Trial period in days (from offer or settings fallback)
            tier: Subscription tier (pro, premium, enterprise)
            success_url: Custom success redirect URL
            cancel_url: Custom cancel redirect URL
        
        Returns dict with session_id and checkout_url.
        """
        customer_id = await self.get_or_create_customer(user_profile, email)
        
        # Use provided values or fall back to settings
        actual_price_id = price_id or settings.stripe_price_id
        actual_trial_days = trial_days if trial_days is not None else settings.stripe_trial_days
        
        if not actual_price_id:
            raise ValueError("No price_id provided and STRIPE_PRICE_ID not configured")
        
        # Build URLs
        frontend = settings.frontend_url
        success = success_url or f"{frontend}/subscription/success?session_id={{CHECKOUT_SESSION_ID}}"
        cancel = cancel_url or f"{frontend}/subscription/cancel"
        
        # Create checkout session with tier in metadata
        session = stripe.checkout.Session.create(
            customer=customer_id,
            payment_method_types=["card"],
            mode="subscription",
            line_items=[{
                "price": actual_price_id,
                "quantity": 1,
            }],
            subscription_data={
                "trial_period_days": actual_trial_days,
                "metadata": {
                    "firebase_uid": user_profile.uid,
                    "tier": tier,
                }
            },
            success_url=success,
            cancel_url=cancel,
            allow_promotion_codes=True,
        )
        
        return {
            "session_id": session.id,
            "checkout_url": session.url,
        }
    
    # -------------------------------------------------------------------------
    # CUSTOMER PORTAL
    # -------------------------------------------------------------------------
    
    async def create_portal_session(
        self,
        user_profile: UserProfile,
        return_url: str | None = None,
    ) -> dict[str, str]:
        """Create a Stripe Customer Portal session for subscription management."""
        if not user_profile.stripe_customer_id:
            raise ValueError("User has no Stripe customer ID")
        
        portal = stripe.billing_portal.Session.create(
            customer=user_profile.stripe_customer_id,
            return_url=return_url or f"{settings.frontend_url}/settings",
        )
        
        return {
            "portal_url": portal.url,
        }
    
    # -------------------------------------------------------------------------
    # WEBHOOK HANDLING
    # -------------------------------------------------------------------------
    
    async def handle_webhook_event(self, event: stripe.Event) -> dict[str, Any]:
        """
        Process Stripe webhook events.
        
        Handles:
        - checkout.session.completed
        - customer.subscription.created
        - customer.subscription.updated
        - customer.subscription.deleted
        - invoice.payment_failed
        """
        event_type = event.type
        data = event.data.object
        
        handlers = {
            "checkout.session.completed": self._handle_checkout_completed,
            "customer.subscription.created": self._handle_subscription_update,
            "customer.subscription.updated": self._handle_subscription_update,
            "customer.subscription.deleted": self._handle_subscription_deleted,
            "invoice.payment_failed": self._handle_payment_failed,
        }
        
        handler = handlers.get(event_type)
        if handler:
            return await handler(data)
        
        return {"handled": False, "event_type": event_type}
    
    async def _handle_checkout_completed(self, session: dict) -> dict[str, Any]:
        """Handle successful checkout - subscription is now active."""
        customer_id = session.get("customer")
        subscription_id = session.get("subscription")
        
        # Find user by customer ID
        result = await self.session.execute(
            select(UserProfile).where(UserProfile.stripe_customer_id == customer_id)
        )
        profile = result.scalar_one_or_none()
        
        if not profile:
            return {"handled": False, "error": "User not found"}
        
        # Update subscription
        profile.subscription_id = subscription_id
        profile.subscription_status = "trialing"  # Will be updated by subscription.created
        profile.updated_at = datetime.utcnow()
        await self.session.commit()
        
        return {"handled": True, "user_uid": profile.uid}
    
    async def _handle_subscription_update(self, subscription: dict) -> dict[str, Any]:
        """Handle subscription creation or update."""
        customer_id = subscription.get("customer")
        
        result = await self.session.execute(
            select(UserProfile).where(UserProfile.stripe_customer_id == customer_id)
        )
        profile = result.scalar_one_or_none()
        
        if not profile:
            return {"handled": False, "error": "User not found"}
        
        # Update subscription details
        profile.subscription_id = subscription.get("id")
        profile.subscription_status = subscription.get("status", "none")
        
        # Get tier from metadata or lookup by price
        metadata = subscription.get("metadata", {})
        tier = metadata.get("tier")
        
        if not tier:
            # Fallback: lookup tier by price_id from subscription items
            items = subscription.get("items", {}).get("data", [])
            if items:
                price_id = items[0].get("price", {}).get("id")
                if price_id:
                    offer_result = await self.session.execute(
                        select(SubscriptionOffer).where(SubscriptionOffer.stripe_price_id == price_id)
                    )
                    offer = offer_result.scalar_one_or_none()
                    if offer:
                        tier = offer.tier
        
        if tier:
            profile.subscription_tier = tier
        
        # Trial end
        trial_end = subscription.get("trial_end")
        if trial_end:
            profile.trial_ends_at = datetime.fromtimestamp(trial_end)
        
        # Current period end
        current_period_end = subscription.get("current_period_end")
        if current_period_end:
            profile.current_period_end = datetime.fromtimestamp(current_period_end)
        
        profile.updated_at = datetime.utcnow()
        await self.session.commit()
        
        return {
            "handled": True,
            "user_uid": profile.uid,
            "status": profile.subscription_status,
            "tier": profile.subscription_tier,
        }
    
    async def _handle_subscription_deleted(self, subscription: dict) -> dict[str, Any]:
        """Handle subscription cancellation."""
        customer_id = subscription.get("customer")
        
        result = await self.session.execute(
            select(UserProfile).where(UserProfile.stripe_customer_id == customer_id)
        )
        profile = result.scalar_one_or_none()
        
        if not profile:
            return {"handled": False, "error": "User not found"}
        
        profile.subscription_status = "canceled"
        profile.updated_at = datetime.utcnow()
        await self.session.commit()
        
        return {"handled": True, "user_uid": profile.uid, "status": "canceled"}
    
    async def _handle_payment_failed(self, invoice: dict) -> dict[str, Any]:
        """Handle failed payment."""
        customer_id = invoice.get("customer")
        
        result = await self.session.execute(
            select(UserProfile).where(UserProfile.stripe_customer_id == customer_id)
        )
        profile = result.scalar_one_or_none()
        
        if not profile:
            return {"handled": False, "error": "User not found"}
        
        profile.subscription_status = "past_due"
        profile.updated_at = datetime.utcnow()
        await self.session.commit()
        
        return {"handled": True, "user_uid": profile.uid, "status": "past_due"}
    
    # -------------------------------------------------------------------------
    # STATUS CHECKS
    # -------------------------------------------------------------------------
    
    async def get_subscription_status(self, user_profile: UserProfile) -> dict[str, Any]:
        """Get current subscription status for a user."""
        return {
            "status": user_profile.subscription_status,
            "has_active_subscription": user_profile.has_active_subscription,
            "is_trial": user_profile.is_trial_active,
            "trial_ends_at": user_profile.trial_ends_at.isoformat() if user_profile.trial_ends_at else None,
            "current_period_end": user_profile.current_period_end.isoformat() if user_profile.current_period_end else None,
        }
    
    @staticmethod
    def verify_webhook_signature(payload: bytes, signature: str) -> stripe.Event:
        """Verify Stripe webhook signature and return event."""
        return stripe.Webhook.construct_event(
            payload,
            signature,
            settings.stripe_webhook_secret,
        )
