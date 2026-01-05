"""
Showdown accounts router - Manage linked Pokémon Showdown accounts.
"""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, update

from core.models.user import ShowdownAccount
from core.utils.dependencies import CurrentUser, DBSession

router = APIRouter(prefix="/api/showdown-accounts", tags=["showdown-accounts"])


class ShowdownAccountCreate(BaseModel):
    """Request to link a Showdown account."""
    username: str
    display_name: str | None = None
    is_primary: bool = False


class ShowdownAccountResponse(BaseModel):
    """Showdown account response."""
    id: UUID
    username: str
    display_name: str | None = None
    is_primary: bool = False
    is_active: bool = True

    class Config:
        from_attributes = True


class ShowdownAccountUpdate(BaseModel):
    """Request to update a Showdown account."""
    display_name: str | None = None
    is_primary: bool | None = None
    is_active: bool | None = None


@router.get("", response_model=list[ShowdownAccountResponse])
async def list_showdown_accounts(
    session: DBSession,
    user: CurrentUser,
    include_inactive: Annotated[bool, Query()] = False,
) -> list[ShowdownAccountResponse]:
    """
    List all linked Showdown accounts for the current user.
    
    By default, only active accounts are returned.
    """
    query = select(ShowdownAccount).where(ShowdownAccount.user_id == user["uid"])
    
    if not include_inactive:
        query = query.where(ShowdownAccount.is_active == True)
    
    query = query.order_by(ShowdownAccount.is_primary.desc(), ShowdownAccount.added_at)
    
    result = await session.execute(query)
    accounts = result.scalars().all()
    
    return [ShowdownAccountResponse.model_validate(acc) for acc in accounts]


@router.post("", response_model=ShowdownAccountResponse, status_code=status.HTTP_201_CREATED)
async def link_showdown_account(
    request: ShowdownAccountCreate,
    session: DBSession,
    user: CurrentUser,
) -> ShowdownAccountResponse:
    """
    Link a new Showdown account to the current user.
    
    If is_primary=true, all other accounts are set to non-primary.
    """
    # Normalize username (Showdown usernames are case-insensitive)
    normalized_username = request.username.lower().replace(" ", "")
    
    # Check if already linked
    existing = await session.execute(
        select(ShowdownAccount).where(
            ShowdownAccount.user_id == user["uid"],
            ShowdownAccount.username.ilike(normalized_username)
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Showdown account '{request.username}' is already linked"
        )
    
    # If setting as primary, unset other primaries
    if request.is_primary:
        await session.execute(
            update(ShowdownAccount)
            .where(ShowdownAccount.user_id == user["uid"])
            .values(is_primary=False)
        )
    
    # Check if this is the first account (auto-set as primary)
    count_result = await session.execute(
        select(ShowdownAccount).where(ShowdownAccount.user_id == user["uid"])
    )
    is_first = len(count_result.scalars().all()) == 0
    
    account = ShowdownAccount(
        user_id=user["uid"],
        username=request.username,
        display_name=request.display_name,
        is_primary=request.is_primary or is_first,  # First account is always primary
    )
    
    session.add(account)
    await session.commit()
    await session.refresh(account)
    
    return ShowdownAccountResponse.model_validate(account)


@router.patch("/{account_id}", response_model=ShowdownAccountResponse)
async def update_showdown_account(
    account_id: UUID,
    request: ShowdownAccountUpdate,
    session: DBSession,
    user: CurrentUser,
) -> ShowdownAccountResponse:
    """
    Update a linked Showdown account.
    """
    result = await session.execute(
        select(ShowdownAccount).where(
            ShowdownAccount.id == account_id,
            ShowdownAccount.user_id == user["uid"]
        )
    )
    account = result.scalar_one_or_none()
    
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Showdown account not found"
        )
    
    # If setting as primary, unset others
    if request.is_primary:
        await session.execute(
            update(ShowdownAccount)
            .where(
                ShowdownAccount.user_id == user["uid"],
                ShowdownAccount.id != account_id
            )
            .values(is_primary=False)
        )
        account.is_primary = True
    
    if request.display_name is not None:
        account.display_name = request.display_name
    if request.is_active is not None:
        account.is_active = request.is_active
    
    await session.commit()
    await session.refresh(account)
    
    return ShowdownAccountResponse.model_validate(account)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_showdown_account(
    account_id: UUID,
    session: DBSession,
    user: CurrentUser,
) -> None:
    """
    Unlink (delete) a Showdown account.
    
    Note: This does not delete replays associated with this username.
    """
    result = await session.execute(
        select(ShowdownAccount).where(
            ShowdownAccount.id == account_id,
            ShowdownAccount.user_id == user["uid"]
        )
    )
    account = result.scalar_one_or_none()
    
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Showdown account not found"
        )
    
    await session.delete(account)
    await session.commit()


@router.post("/{account_id}/set-primary", response_model=ShowdownAccountResponse)
async def set_primary_account(
    account_id: UUID,
    session: DBSession,
    user: CurrentUser,
) -> ShowdownAccountResponse:
    """
    Set a Showdown account as the primary account.
    """
    result = await session.execute(
        select(ShowdownAccount).where(
            ShowdownAccount.id == account_id,
            ShowdownAccount.user_id == user["uid"]
        )
    )
    account = result.scalar_one_or_none()
    
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Showdown account not found"
        )
    
    # Unset all other primaries
    await session.execute(
        update(ShowdownAccount)
        .where(
            ShowdownAccount.user_id == user["uid"],
            ShowdownAccount.id != account_id
        )
        .values(is_primary=False)
    )
    
    account.is_primary = True
    await session.commit()
    await session.refresh(account)
    
    return ShowdownAccountResponse.model_validate(account)
