"""
VGC Meta Statistics Service

Fetches VGC meta usage statistics from data.pkmn.cc (Smogon stats).
This source provides COMPLETE data for all Pokemon, unlike Pikalytics
which only has full data for rank 1.
"""
import httpx
from datetime import datetime, timedelta
from typing import Any
from dataclasses import dataclass


# =============================================================================
# CONFIGURATION
# =============================================================================

# Primary data source - has complete data for all Pokemon
PKMN_CC_BASE = "https://data.pkmn.cc/stats"

# VGC Format mappings
VGC_FORMATS = {
    "F": "gen9vgc2026",   # Current official (Reg F is part of 2026 season)
    "G": "gen9vgc2025",
    "H": "gen9vgc2025",
    "I": "gen9vgc2026",
    "2024": "gen9vgc2024",
    "2025": "gen9vgc2025",
    "2026": "gen9vgc2026",
}


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class PokemonUsage:
    """Pokemon usage statistics."""
    name: str
    rank: int
    usage_percent: float
    types: list[str] | None = None


@dataclass
class PokemonMeta:
    """Detailed meta statistics for a Pokemon."""
    name: str
    rank: int
    usage_percent: float
    abilities: dict[str, float]
    items: dict[str, float]
    spreads: dict[str, float]
    teammates: dict[str, float] | None = None
    moves: dict[str, float] | None = None


# =============================================================================
# META SERVICE
# =============================================================================

class MetaService:
    """
    VGC Meta Statistics Service.
    
    Uses data.pkmn.cc for complete Smogon usage data.
    """
    
    def __init__(self):
        self._cache: dict[str, tuple[datetime, dict]] = {}
        self._cache_duration = timedelta(hours=6)
    
    def _get_format_string(self, regulation: str) -> str:
        """Get format string for regulation."""
        regulation = regulation.upper()
        return VGC_FORMATS.get(regulation, "gen9vgc2026")
    
    def _get_date_string(self) -> str:
        """Get data month for reference."""
        now = datetime.now()
        prev_month = now.replace(day=1) - timedelta(days=1)
        return prev_month.strftime("%Y-%m")
    
    async def fetch_meta(
        self,
        regulation: str = "F",
        rating: str = "1760",  # Not used by pkmn.cc but kept for API compat
    ) -> dict:
        """
        Fetch complete meta statistics from data.pkmn.cc.
        
        Returns dict with 'battles' and 'pokemon' keys.
        """
        cache_key = f"{regulation}"
        
        # Check cache
        if cache_key in self._cache:
            cached_time, cached_data = self._cache[cache_key]
            if datetime.now() - cached_time < self._cache_duration:
                return cached_data
        
        # Build URL
        format_str = self._get_format_string(regulation)
        url = f"{PKMN_CC_BASE}/{format_str}.json"
        
        async with httpx.AsyncClient() as client:
            response = await client.get(url, timeout=30, follow_redirects=True)
            response.raise_for_status()
            data = response.json()
        
        # Cache result
        self._cache[cache_key] = (datetime.now(), data)
        
        return data
    
    async def get_pokemon_list(
        self,
        regulation: str = "F",
        limit: int = 50,
    ) -> list[dict]:
        """
        Get top Pokemon sorted by usage with complete data.
        
        Returns list of Pokemon dicts with all meta info.
        """
        data = await self.fetch_meta(regulation)
        pokemon_dict = data.get("pokemon", {})
        
        # Sort by weighted usage
        sorted_pokemon = sorted(
            pokemon_dict.items(),
            key=lambda x: x[1].get("usage", {}).get("weighted", 0),
            reverse=True
        )
        
        results = []
        for rank, (name, p) in enumerate(sorted_pokemon[:limit], 1):
            usage = p.get("usage", {})
            
            # Convert items dict to sorted list
            items_dict = p.get("items", {})
            items_list = [
                {"item": item, "percent": f"{pct*100:.2f}"}
                for item, pct in sorted(items_dict.items(), key=lambda x: x[1], reverse=True)
            ]
            
            # Convert abilities
            abilities_dict = p.get("abilities", {})
            abilities_list = [
                {"ability": ab, "percent": f"{pct*100:.2f}"}
                for ab, pct in sorted(abilities_dict.items(), key=lambda x: x[1], reverse=True)
            ]
            
            # Convert spreads (top 10)
            spreads_dict = p.get("spreads", {})
            spreads_list = []
            for spread, pct in sorted(spreads_dict.items(), key=lambda x: x[1], reverse=True)[:10]:
                # Parse spread format: "Nature:HP/Atk/Def/SpA/SpD/Spe"
                if ":" in spread:
                    nature, evs = spread.split(":", 1)
                    spreads_list.append({
                        "nature": nature,
                        "ev": evs,
                        "percent": f"{pct*100:.2f}"
                    })
            
            # Convert teammates (if available)
            teammates_dict = p.get("teammates", {})
            teammates_list = [
                {"pokemon": tm, "percent": f"{pct*100:.2f}"}
                for tm, pct in sorted(teammates_dict.items(), key=lambda x: x[1], reverse=True)[:10]
            ] if teammates_dict else []
            
            # Convert moves (if available in stats)
            moves_dict = p.get("moves", {})
            moves_list = [
                {"move": mv, "percent": f"{pct*100:.2f}"}
                for mv, pct in sorted(moves_dict.items(), key=lambda x: x[1], reverse=True)[:10]
            ] if moves_dict else []
            
            results.append({
                "name": name,
                "rank": rank,
                "usage_percent": usage.get("weighted", 0) * 100,
                "items": items_list[:5],
                "abilities": abilities_list,
                "spreads": spreads_list,
                "teammates": teammates_list,
                "moves": moves_list,
            })
        
        return results
    
    async def get_pokemon_details(
        self,
        pokemon_name: str,
        regulation: str = "F",
        rating: str = "1760",
    ) -> dict | None:
        """Get detailed stats for a specific Pokemon."""
        data = await self.fetch_meta(regulation)
        pokemon_dict = data.get("pokemon", {})
        
        # Case-insensitive lookup
        for name, p in pokemon_dict.items():
            if name.lower() == pokemon_name.lower():
                usage = p.get("usage", {})
                
                # Find rank
                sorted_pokemon = sorted(
                    pokemon_dict.items(),
                    key=lambda x: x[1].get("usage", {}).get("weighted", 0),
                    reverse=True
                )
                rank = next(
                    (i for i, (n, _) in enumerate(sorted_pokemon, 1) if n == name),
                    0
                )
                
                return {
                    "name": name,
                    "rank": rank,
                    "usage_percent": usage.get("weighted", 0) * 100,
                    "abilities": p.get("abilities", {}),
                    "items": p.get("items", {}),
                    "spreads": p.get("spreads", {}),
                    "teammates": p.get("teammates", {}),
                }
        
        return None


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

async def get_current_meta(regulation: str = "F", limit: int = 20) -> list[dict]:
    """Get top Pokemon in current meta."""
    service = MetaService()
    return await service.get_pokemon_list(regulation, limit)
