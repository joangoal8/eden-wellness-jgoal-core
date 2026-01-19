"""
Pokemon Sets Recommendation Service

Aggregates set recommendations from:
1. User's saved teams (personalized)
2. VGC Meta usage data (community)
3. Benchmark tournament teams (pro-validated)
"""
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.models.team import Team, TeamSlot
from core.models.benchmark_teams import BenchmarkTeam, BenchmarkTeamSlot
from core.models.pokedex import Pokemon, Item, Ability, Type, Move
from core.services.meta_service import MetaService


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class MoveData:
    id: int
    name: str
    type: str | None = None


@dataclass
class ItemData:
    id: int
    name: str
    sprite_url: str | None = None


@dataclass
class AbilityData:
    id: int
    name: str


@dataclass
class TeraTypeData:
    id: int
    name: str


@dataclass
class RecommendedSet:
    """A recommended Pokemon set with confidence score."""
    source: str  # "user" | "meta" | "benchmark"
    confidence: float  # 0-1
    
    item: ItemData | None = None
    ability: AbilityData | None = None
    tera_type: TeraTypeData | None = None
    nature: str | None = None
    evs: dict[str, int] = field(default_factory=dict)
    moves: list[MoveData] = field(default_factory=list)
    
    # Context for display
    usage_context: str = ""


# =============================================================================
# RECOMMENDATION SERVICE
# =============================================================================

class RecommendationService:
    """
    Aggregates Pokemon set recommendations from multiple sources.
    """
    
    def __init__(self, session: AsyncSession):
        self.session = session
        self.meta_service = MetaService()
    
    async def get_pokemon_sets(
        self,
        pokemon_name: str,
        user_id: str | None = None,
        regulation: str = "F",
        sources: list[str] | None = None,
        limit: int = 5,
    ) -> dict:
        """
        Get recommended sets for a Pokemon.
        
        Args:
            pokemon_name: Pokemon name (e.g., "Flutter Mane")
            user_id: Optional user ID for personalized recs
            regulation: VGC regulation
            sources: Filter sources ["user", "meta", "benchmark"]
            limit: Max sets to return
        
        Returns:
            Dict with pokemon info and recommended_sets list
        """
        sources = sources or ["user", "meta", "benchmark"]
        
        # 1. Resolve Pokemon
        pokemon_slug = pokemon_name.lower().replace(" ", "-")
        result = await self.session.execute(
            select(Pokemon).where(Pokemon.name == pokemon_slug)
        )
        db_pokemon = result.scalar_one_or_none()
        
        if not db_pokemon:
            # Try partial match
            result = await self.session.execute(
                select(Pokemon).where(Pokemon.name.ilike(f"%{pokemon_slug}%"))
            )
            db_pokemon = result.scalar_one_or_none()
        
        if not db_pokemon:
            return {
                "pokemon": pokemon_name,
                "pokemon_id": None,
                "sprite_official": None,
                "recommended_sets": [],
                "error": "Pokemon not found"
            }
        
        # 2. Collect sets from each source
        all_sets: list[RecommendedSet] = []
        
        if "user" in sources and user_id:
            user_sets = await self._get_user_sets(db_pokemon.id, user_id)
            all_sets.extend(user_sets)
        
        if "meta" in sources:
            meta_sets = await self._get_meta_sets(pokemon_name, regulation)
            all_sets.extend(meta_sets)
        
        if "benchmark" in sources:
            benchmark_sets = await self._get_benchmark_sets(db_pokemon.id, regulation)
            all_sets.extend(benchmark_sets)
        
        # 3. Rank and deduplicate
        ranked_sets = self._rank_and_dedupe(all_sets, limit)
        
        return {
            "pokemon": db_pokemon.name,
            "pokemon_id": db_pokemon.id,
            "sprite_official": db_pokemon.sprite_official,
            "recommended_sets": [self._set_to_dict(s) for s in ranked_sets]
        }
    
    async def _get_user_sets(
        self, 
        pokemon_id: int, 
        user_id: str
    ) -> list[RecommendedSet]:
        """Get sets from user's saved teams."""
        result = await self.session.execute(
            select(TeamSlot)
            .join(Team)
            .where(TeamSlot.pokemon_id == pokemon_id)
            .where(Team.user_id == user_id)
            .options(
                selectinload(TeamSlot.item),
                selectinload(TeamSlot.ability),
                selectinload(TeamSlot.tera_type),
                selectinload(TeamSlot.move1).selectinload(Move.type),
                selectinload(TeamSlot.move2).selectinload(Move.type),
                selectinload(TeamSlot.move3).selectinload(Move.type),
                selectinload(TeamSlot.move4).selectinload(Move.type),
            )
            .order_by(Team.updated_at.desc())
            .limit(10)
        )
        slots = result.scalars().all()
        
        sets = []
        for slot in slots:
            rec_set = RecommendedSet(
                source="user",
                confidence=0.8,  # High base confidence for user sets
                item=ItemData(
                    id=slot.item.id,
                    name=slot.item.name,
                    sprite_url=slot.item.sprite_url
                ) if slot.item else None,
                ability=AbilityData(
                    id=slot.ability.id,
                    name=slot.ability.name
                ) if slot.ability else None,
                tera_type=TeraTypeData(
                    id=slot.tera_type.id,
                    name=slot.tera_type.name
                ) if slot.tera_type else None,
                nature=slot.nature,
                evs=slot.evs or {},
                moves=self._extract_moves(slot),
                usage_context="From your saved teams"
            )
            sets.append(rec_set)
        
        return sets
    
    async def _get_meta_sets(
        self, 
        pokemon_name: str, 
        regulation: str
    ) -> list[RecommendedSet]:
        """Get sets from VGC meta usage data."""
        try:
            pokemon_list = await self.meta_service.get_pokemon_list(regulation, limit=100)
        except Exception:
            return []
        
        # Find Pokemon in meta data
        pokemon_lower = pokemon_name.lower().replace("-", " ")
        meta_data = None
        for p in pokemon_list:
            if p["name"].lower().replace("-", " ") == pokemon_lower:
                meta_data = p
                break
        
        if not meta_data:
            return []
        
        # Build set from most common choices
        items = meta_data.get("items", [])
        abilities = meta_data.get("abilities", [])
        spreads = meta_data.get("spreads", [])
        moves = meta_data.get("moves", [])
        
        sets = []
        
        # Create top set from most common options
        if items or moves:
            top_item = items[0] if items else None
            top_ability = abilities[0] if abilities else None
            top_spread = spreads[0] if spreads else None
            top_moves = moves[:4] if moves else []
            
            # Parse spread
            nature = None
            evs = {}
            if top_spread:
                nature = top_spread.get("nature")
                ev_str = top_spread.get("ev", "")
                if ev_str:
                    ev_parts = ev_str.split("/")
                    stat_names = ["hp", "atk", "def", "spa", "spd", "spe"]
                    for i, val in enumerate(ev_parts):
                        if i < len(stat_names):
                            try:
                                evs[stat_names[i]] = int(val)
                            except ValueError:
                                pass
            
            # Lookup items/abilities/moves from DB for enrichment
            item_data = None
            if top_item:
                item_slug = top_item["item"].lower().replace(" ", "-")
                result = await self.session.execute(
                    select(Item).where(Item.name == item_slug)
                )
                db_item = result.scalar_one_or_none()
                if db_item:
                    item_data = ItemData(db_item.id, db_item.name, db_item.sprite_url)
            
            ability_data = None
            if top_ability:
                ability_slug = top_ability["ability"].lower().replace(" ", "-")
                result = await self.session.execute(
                    select(Ability).where(Ability.name == ability_slug)
                )
                db_ability = result.scalar_one_or_none()
                if db_ability:
                    ability_data = AbilityData(db_ability.id, db_ability.name)
            
            # Lookup moves
            move_data_list = []
            for m in top_moves:
                move_slug = m["move"].lower().replace(" ", "-")
                result = await self.session.execute(
                    select(Move).options(selectinload(Move.type)).where(Move.name == move_slug)
                )
                db_move = result.scalar_one_or_none()
                if db_move:
                    move_data_list.append(MoveData(
                        db_move.id, 
                        db_move.name, 
                        db_move.type.name if db_move.type else None
                    ))
            
            usage = meta_data.get("usage_percent", 0)
            rec_set = RecommendedSet(
                source="meta",
                confidence=min(usage / 100, 0.95),
                item=item_data,
                ability=ability_data,
                nature=nature,
                evs=evs,
                moves=move_data_list,
                usage_context=f"{usage:.1f}% meta usage in Reg {regulation}"
            )
            sets.append(rec_set)
        
        return sets
    
    async def _get_benchmark_sets(
        self, 
        pokemon_id: int, 
        regulation: str
    ) -> list[RecommendedSet]:
        """Get sets from benchmark tournament teams."""
        result = await self.session.execute(
            select(BenchmarkTeamSlot)
            .join(BenchmarkTeam)
            .where(BenchmarkTeamSlot.pokemon_id == pokemon_id)
            .where(BenchmarkTeam.regulation == regulation.upper())
            .where(BenchmarkTeam.is_parsed == True)
            .options(
                selectinload(BenchmarkTeamSlot.item),
                selectinload(BenchmarkTeamSlot.ability),
                selectinload(BenchmarkTeamSlot.tera_type),
                selectinload(BenchmarkTeamSlot.move1).selectinload(Move.type),
                selectinload(BenchmarkTeamSlot.move2).selectinload(Move.type),
                selectinload(BenchmarkTeamSlot.move3).selectinload(Move.type),
                selectinload(BenchmarkTeamSlot.move4).selectinload(Move.type),
                selectinload(BenchmarkTeamSlot.team),
            )
            .order_by(BenchmarkTeam.date_shared.desc())
            .limit(20)
        )
        slots = result.scalars().all()
        
        sets = []
        for slot in slots:
            team = slot.team
            placement_boost = 0.1 if team and team.placement and "1st" in team.placement else 0
            
            context = "From tournament teams"
            if team:
                if team.placement:
                    context = f"{team.placement} at {team.tournament or 'tournament'}"
                elif team.tournament:
                    context = f"From {team.tournament}"
            
            rec_set = RecommendedSet(
                source="benchmark",
                confidence=0.6 + placement_boost,
                item=ItemData(
                    id=slot.item.id,
                    name=slot.item.name,
                    sprite_url=slot.item.sprite_url
                ) if slot.item else None,
                ability=AbilityData(
                    id=slot.ability.id,
                    name=slot.ability.name
                ) if slot.ability else None,
                tera_type=TeraTypeData(
                    id=slot.tera_type.id,
                    name=slot.tera_type.name
                ) if slot.tera_type else None,
                nature=slot.nature,
                evs=slot.evs or {},
                moves=self._extract_moves(slot),
                usage_context=context
            )
            sets.append(rec_set)
        
        return sets
    
    def _extract_moves(self, slot) -> list[MoveData]:
        """Extract moves from a slot."""
        moves = []
        for move in [slot.move1, slot.move2, slot.move3, slot.move4]:
            if move:
                moves.append(MoveData(
                    id=move.id,
                    name=move.name,
                    type=move.type.name if move.type else None
                ))
        return moves
    
    def _rank_and_dedupe(
        self, 
        sets: list[RecommendedSet], 
        limit: int
    ) -> list[RecommendedSet]:
        """Rank sets by confidence and deduplicate similar ones."""
        if not sets:
            return []
        
        # Sort by confidence descending
        sorted_sets = sorted(sets, key=lambda s: s.confidence, reverse=True)
        
        # Simple deduplication: keep unique by (item, nature, top move)
        seen = set()
        unique_sets = []
        for s in sorted_sets:
            key = (
                s.item.name if s.item else None,
                s.nature,
                s.moves[0].name if s.moves else None
            )
            if key not in seen:
                seen.add(key)
                unique_sets.append(s)
        
        return unique_sets[:limit]
    
    def _set_to_dict(self, rec_set: RecommendedSet) -> dict:
        """Convert RecommendedSet to API response dict."""
        return {
            "source": rec_set.source,
            "confidence": round(rec_set.confidence, 2),
            "item": {
                "id": rec_set.item.id,
                "name": rec_set.item.name,
                "sprite_url": rec_set.item.sprite_url
            } if rec_set.item else None,
            "ability": {
                "id": rec_set.ability.id,
                "name": rec_set.ability.name
            } if rec_set.ability else None,
            "tera_type": {
                "id": rec_set.tera_type.id,
                "name": rec_set.tera_type.name
            } if rec_set.tera_type else None,
            "nature": rec_set.nature,
            "evs": rec_set.evs,
            "moves": [
                {"id": m.id, "name": m.name, "type": m.type}
                for m in rec_set.moves
            ],
            "usage_context": rec_set.usage_context
        }
