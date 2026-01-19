"""
Recommendations API Router

Provides personalized recommendations aggregating data from:
- User's saved teams
- VGC Meta usage statistics
- Benchmark tournament teams
"""
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from core.services.recommendation_service import RecommendationService
from core.utils.dependencies import CurrentUser, DBSession


router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


# =============================================================================
# SCHEMAS
# =============================================================================

class MoveSchema(BaseModel):
    id: int
    name: str
    type: str | None = None


class ItemSchema(BaseModel):
    id: int
    name: str
    sprite_url: str | None = None


class AbilitySchema(BaseModel):
    id: int
    name: str


class TeraTypeSchema(BaseModel):
    id: int
    name: str


class RecommendedSetSchema(BaseModel):
    source: str
    confidence: float
    item: ItemSchema | None = None
    ability: AbilitySchema | None = None
    tera_type: TeraTypeSchema | None = None
    nature: str | None = None
    evs: dict[str, int] = {}
    moves: list[MoveSchema] = []
    usage_context: str = ""


class PokemonSetsResponse(BaseModel):
    pokemon: str
    pokemon_id: int | None
    sprite_official: str | None = None
    recommended_sets: list[RecommendedSetSchema]
    error: str | None = None


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/pokemon/{pokemon}/sets", response_model=PokemonSetsResponse)
async def get_pokemon_sets(
    pokemon: str,
    user: CurrentUser,
    session: DBSession,
    regulation: str = Query("F", description="VGC regulation (F, G, H, I)"),
    source: str = Query("all", description="Filter: user, meta, benchmark, or all"),
    limit: int = Query(5, ge=1, le=20, description="Max sets to return"),
) -> PokemonSetsResponse:
    """
    Get recommended Pokemon sets from multiple sources.
    
    Aggregates data from:
    - **user**: Your saved teams (personalized, highest priority)
    - **meta**: VGC meta usage statistics
    - **benchmark**: Tournament-winning teams
    
    Sets are ranked by confidence score and deduplicated.
    """
    # Parse sources
    if source == "all":
        sources = ["user", "meta", "benchmark"]
    else:
        sources = [s.strip() for s in source.split(",")]
    
    service = RecommendationService(session)
    
    result = await service.get_pokemon_sets(
        pokemon_name=pokemon.replace("-", " ").title(),
        user_id=user["uid"],
        regulation=regulation.upper(),
        sources=sources,
        limit=limit,
    )
    
    return PokemonSetsResponse(**result)
