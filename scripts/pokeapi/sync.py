"""
PokéAPI Synchronization Script.

Fetches data from PokéAPI and populates the local database.
Features:
- Idempotent (safe to run multiple times)
- Fetches: Pokemon, Types, Moves, Abilities, Items
- Handles relationships and sprite prioritization
"""
import asyncio
import httpx
from typing import List, Dict, Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as pg_insert

from core.database import get_engine, get_async_session_maker
from core.models.pokedex import Pokemon, Move, Ability, Type, Item, PokemonTypeLink, PokemonAbilityLink, PokemonMoveLink

BASE_URL = "https://pokeapi.co/api/v2"
MAX_CONCURRENT_REQUESTS = 10
BATCH_SIZE = 50

# ============================================================================
# UTILS
# ============================================================================

def get_id_from_url(url: str) -> int:
    """Extract ID from PokéAPI URL."""
    return int(url.rstrip("/").split("/")[-1])

def clean_flavor_text(entries: list[dict], lang: str = "en") -> str | None:
    """Extract and clean flavor text."""
    for entry in entries:
        if entry["language"]["name"] == lang:
            # Use .get() to avoid KeyError if flavor_text is missing (e.g. for Abilities)
            text = entry.get("flavor_text") or entry.get("effect") or ""
            return text.replace("\n", " ").replace("\f", " ").replace("  ", " ").strip()
    return None

def get_sprite_url(sprites: dict) -> str | None:
    """Get prioritized sprite URL."""
    # 1. Official Artwork
    try:
        url = sprites["other"]["official-artwork"]["front_default"]
        if url: return url
    except (KeyError, TypeError):
        pass
    
    # 2. Dream World
    try:
        url = sprites["other"]["dream_world"]["front_default"]
        if url: return url
    except (KeyError, TypeError):
        pass
        
    # 3. Default
    return sprites.get("front_default")

# ============================================================================
# SYNC WORKERS
# ============================================================================

class PokeApiSyncer:
    def __init__(self):
        self.session_maker = get_async_session_maker()
        self.client = httpx.AsyncClient(timeout=30.0)
        self.sem = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def close(self):
        await self.client.aclose()

    async def fetch_list(self, endpoint: str, limit: int = 10000) -> List[dict]:
        """Fetch list of all resources for an endpoint."""
        print(f"Fetching list from {endpoint}...")
        resp = await self.client.get(f"{BASE_URL}/{endpoint}?limit={limit}")
        return resp.json()["results"]

    async def fetch_detail(self, url: str) -> dict | None:
        """Fetch detail with semaphore."""
        async with self.sem:
            try:
                # print(f"Fetching {url}...")
                resp = await self.client.get(url)
                if resp.status_code == 200:
                    return resp.json()
                print(f"Failed to fetch {url}: {resp.status_code}")
                return None
            except Exception as e:
                print(f"Error fetching {url}: {e}")
                return None

    # -------------------------------------------------------------------------
    # SYNC TYPES
    # -------------------------------------------------------------------------
    async def sync_types(self):
        print("Syncing Types...")
        results = await self.fetch_list("type")
        
        async with self.session_maker() as session:
            for item in results:
                type_id = get_id_from_url(item["url"])
                obj = Type(id=type_id, name=item["name"])
                await session.merge(obj)
            await session.commit()
        print(f"Synced {len(results)} types.")

    # -------------------------------------------------------------------------
    # SYNC ABILITIES
    # -------------------------------------------------------------------------
    async def sync_abilities(self):
        print("Syncing Abilities...")
        results = await self.fetch_list("ability")
        
        # Determine batches
        chunks = [results[i:i + BATCH_SIZE] for i in range(0, len(results), BATCH_SIZE)]
        
        async with self.session_maker() as session:
            for chunk in chunks:
                tasks = [self.fetch_detail(item["url"]) for item in chunk]
                details = await asyncio.gather(*tasks)
                
                for data in details:
                    if not data: continue
                    
                    effect_entries = data.get("effect_entries", [])
                    effect = clean_flavor_text(effect_entries)
                    # Short effect
                    short_effect = None
                    for entry in effect_entries:
                         if entry["language"]["name"] == "en":
                             short_effect = entry.get("short_effect", "").replace("\n", " ")
                             break
                    
                    obj = Ability(
                        id=data["id"],
                        name=data["name"],
                        effect=effect,
                        short_effect=short_effect
                    )
                    await session.merge(obj)
                await session.commit()
                print(f"Processed batch of {len(chunk)} abilities")

    # -------------------------------------------------------------------------
    # SYNC MOVES
    # -------------------------------------------------------------------------
    async def sync_moves(self):
        print("Syncing Moves...")
        results = await self.fetch_list("move", limit=1000) # Limit to 1000 for safety, API has ~900
        
        chunks = [results[i:i + BATCH_SIZE] for i in range(0, len(results), BATCH_SIZE)]
        
        async with self.session_maker() as session:
            for chunk in chunks:
                tasks = [self.fetch_detail(item["url"]) for item in chunk]
                details = await asyncio.gather(*tasks)
                
                for data in details:
                    if not data: continue
                    
                    # Flavor text
                    flavor = clean_flavor_text(data.get("flavor_text_entries", []))
                    
                    obj = Move(
                        id=data["id"],
                        name=data["name"],
                        accuracy=data["accuracy"],
                        effect_chance=data["effect_chance"],
                        pp=data.get("pp", 0) or 0,
                        priority=data["priority"],
                        power=data["power"],
                        damage_class=data["damage_class"]["name"],
                        effect_entries=data.get("effect_entries"),
                        stat_changes=data.get("stat_changes"),
                        flavor_text=flavor,
                        type_id=get_id_from_url(data["type"]["url"])
                    )
                    await session.merge(obj)
                await session.commit()
                print(f"Processed batch of {len(chunk)} moves")

    # -------------------------------------------------------------------------
    # SYNC ITEMS
    # -------------------------------------------------------------------------
    async def sync_items(self):
        print("Syncing Items (Filtered)...")
        # Categories relevant for competitive battles
        TARGET_CATEGORIES = [
            "held-items", "choice", "effort-training", "healing", 
            "jewels", "medicine", "mega-stones", "memories", "plates", 
            "species-specific", "spices", "status-cures", "type-enhancement",
            "z-crystals", "revival"
        ]
        
        all_items = []
        for cat in TARGET_CATEGORIES:
            print(f"Fetching category: {cat}")
            try:
                # Fetch category details to get list of items
                resp = await self.client.get(f"{BASE_URL}/item-category/{cat}")
                if resp.status_code == 200:
                    data = resp.json()
                    all_items.extend(data["items"])
            except Exception as e:
                print(f"Error fetching category {cat}: {e}")
        
        # Deduplicate items by URL
        unique_items = {item["url"]: item for item in all_items}.values()
        print(f"Found {len(unique_items)} unique competitive items.")

        chunks = [list(unique_items)[i:i + BATCH_SIZE] for i in range(0, len(unique_items), BATCH_SIZE)]
        
        async with self.session_maker() as session:
            for chunk in chunks:
                tasks = [self.fetch_detail(item["url"]) for item in chunk]
                details = await asyncio.gather(*tasks)
                
                for data in details:
                    if not data: continue
                    
                    effect_entries = data.get("effect_entries", [])
                    effect = clean_flavor_text(effect_entries) or "No description."
                    short_effect = None
                    for entry in effect_entries:
                         if entry["language"]["name"] == "en":
                             short_effect = entry.get("short_effect", "").replace("\n", " ")
                             break
                             
                    sprite = data["sprites"].get("default")
                    category = data["category"]["name"]
                    
                    obj = Item(
                        id=data["id"],
                        name=data["name"],
                        effect=effect,
                        short_effect=short_effect,
                        category=category,
                        cost=data.get("cost", 0),
                        fling_power=data.get("fling_power"),
                        sprite_url=sprite
                    )
                    await session.merge(obj)
                await session.commit()
                print(f"Processed batch of {len(chunk)} items")

    # -------------------------------------------------------------------------
    # SYNC POKEMON
    # -------------------------------------------------------------------------
    async def sync_pokemon(self):
        print("Syncing Pokemon (up to 1350)...")
        results = await self.fetch_list("pokemon", limit=1350)
        
        # Determine start index (optional optimization) or just process everything idempotent
        chunks = [results[i:i + BATCH_SIZE] for i in range(0, len(results), BATCH_SIZE)]
        
        async with self.session_maker() as session:
            for chunk in chunks:
                tasks = [self.fetch_detail(item["url"]) for item in chunk]
                details = await asyncio.gather(*tasks)
                
                for data in details:
                    if not data: continue
                    
                    # Extract Stats
                    stats = {s["stat"]["name"].replace("-", "_"): s["base_stat"] for s in data["stats"]}
                    
                    # Create Pokemon
                    pkmn = Pokemon(
                        id=data["id"],
                        name=data["name"],
                        base_experience=data["base_experience"],
                        height=data["height"],
                        weight=data["weight"],
                        order=data["order"],
                        hp=stats.get("hp", 0),
                        attack=stats.get("attack", 0),
                        defense=stats.get("defense", 0),
                        special_attack=stats.get("special_attack", 0),
                        special_defense=stats.get("special_defense", 0),
                        speed=stats.get("speed", 0),
                        sprite_front_default=data["sprites"].get("front_default"),
                        sprite_official=data["sprites"]["other"]["official-artwork"]["front_default"],
                        sprite_icon=data["sprites"]["versions"]["generation-viii"]["icons"]["front_default"] # fallback icon
                    )
                    await session.merge(pkmn)
                    
                    # Links (Types)
                    for t in data["types"]:
                        link = PokemonTypeLink(
                            pokemon_id=data["id"],
                            type_id=get_id_from_url(t["type"]["url"]),
                            slot=t["slot"]
                        )
                        await session.merge(link)
                        
                    # Links (Abilities) - DEDUPLICATED
                    seen_ability_ids = set()
                    for a in data["abilities"]:
                        ability_id = get_id_from_url(a["ability"]["url"])
                        # If duplicate ability on same pokemon, skip (database constraint)
                        if ability_id in seen_ability_ids:
                            continue
                        seen_ability_ids.add(ability_id)
                        
                        link = PokemonAbilityLink(
                            pokemon_id=data["id"],
                            ability_id=ability_id,
                            is_hidden=a["is_hidden"],
                            slot=a["slot"]
                        )
                        await session.merge(link)
                        
                    # Links (Moves) - Populate PokemonMoveLink
                    # For competitive relevance, we only sync moves learned via level-up, machine, or tutor
                    seen_move_ids = set()
                    for m in data.get("moves", []):
                        move_id = get_id_from_url(m["move"]["url"])
                        
                        # Skip duplicates
                        if move_id in seen_move_ids:
                            continue
                            
                        # Extract learn method from version_group_details
                        # We pick the first available learn method
                        learn_method = "level-up"  # default
                        for vg in m.get("version_group_details", []):
                            lm = vg.get("move_learn_method", {}).get("name", "")
                            if lm in ["level-up", "machine", "tutor", "egg"]:
                                learn_method = lm
                                break
                        
                        seen_move_ids.add(move_id)
                        
                        link = PokemonMoveLink(
                            pokemon_id=data["id"],
                            move_id=move_id,
                            learn_method=learn_method
                        )
                        await session.merge(link)

                await session.commit()
                print(f"Processed batch of {len(chunk)} pokemon")


async def main():
    syncer = PokeApiSyncer()
    try:
        # Order matters for foreign keys
        # await syncer.sync_types()      # Done
        # await syncer.sync_abilities()  # Done
        # await syncer.sync_moves()      # Done
        
        await syncer.sync_items()      # New!
        await syncer.sync_pokemon()    # Continue (idempotent)
        print("✅ Sync Complete!")
    finally:
        await syncer.close()

if __name__ == "__main__":
    asyncio.run(main())
