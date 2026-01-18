"""
VGC Meta Statistics AI Tool

Optimized for single-call data retrieval.
Provides meta analysis capabilities for the AI agent.
"""
from typing import Any

from core.services.meta_service import MetaService


async def get_meta_usage_tool(
    regulation: str = "F",
    limit: int = 20,
) -> str:
    """
    Get top Pokemon usage in the current VGC meta.
    
    Returns a comprehensive list of the most used Pokemon
    with their usage percentages, top items, moves, and teammates.
    
    Args:
        regulation: VGC regulation (F is current official)
        limit: Number of top Pokemon to return
    
    Returns:
        Formatted string with complete meta analysis
    """
    service = MetaService()
    
    try:
        raw_data = await service.fetch_meta(regulation, "1760")
    except Exception as e:
        return f"Error fetching meta data: {e}"
    
    if not raw_data:
        return f"No data available for Regulation {regulation}"
    
    lines = [
        f"**VGC 2026 Regulation {regulation} Meta (1760+ Rating)**",
        f"Data from: {service._get_date_string()}",
        "",
    ]
    
    for p in raw_data[:limit]:
        name = p.get("name", "Unknown")
        rank = p.get("rank", "?")
        usage = p.get("percent", 0)
        types = "/".join(p.get("types", []))
        
        # Top items
        items = p.get("items", [])[:3]
        item_str = ", ".join([f"{i['item']}" for i in items]) if items else "N/A"
        
        # Top moves
        moves = p.get("moves", [])[:4]
        move_str = ", ".join([m['move'] for m in moves]) if moves else "N/A"
        
        lines.append(f"**{rank}. {name}** ({types}) - {usage}%")
        lines.append(f"   Items: {item_str}")
        lines.append(f"   Moves: {move_str}")
        lines.append("")
    
    return "\n".join(lines)


async def get_pokemon_meta_details_tool(
    pokemon: str,
    regulation: str = "F",
) -> str:
    """
    Get complete meta statistics for a specific Pokemon.
    
    Returns everything needed for team building:
    items, moves, EV spreads, abilities, and teammates
    with usage percentages.
    
    Args:
        pokemon: Pokemon name (e.g., "Flutter Mane", "Incineroar")
        regulation: VGC regulation
    
    Returns:
        Comprehensive Pokemon meta analysis
    """
    service = MetaService()
    
    try:
        raw_data = await service.fetch_meta(regulation, "1760")
    except Exception as e:
        return f"Error fetching data: {e}"
    
    # Find Pokemon
    pokemon_lower = pokemon.lower()
    p = None
    for entry in raw_data:
        if entry.get("name", "").lower() == pokemon_lower:
            p = entry
            break
    
    if not p:
        return f"Pokemon '{pokemon}' not found in Regulation {regulation} meta"
    
    lines = [
        f"**{p['name']}** - Rank #{p.get('rank', '?')} ({p.get('percent', 0)}% usage)",
        f"Types: {'/'.join(p.get('types', []))}",
        "",
        "**Items:**",
    ]
    
    for item in p.get("items", [])[:5]:
        lines.append(f"  • {item.get('item', '?')} - {item.get('percent', 0)}%")
    
    lines.extend(["", "**Moves:**"])
    for move in p.get("moves", [])[:8]:
        lines.append(f"  • {move.get('move', '?')} - {move.get('percent', 0)}%")
    
    lines.extend(["", "**EV Spreads:**"])
    for spread in p.get("spreads", [])[:5]:
        nature = spread.get('nature', '?')
        ev = spread.get('ev', '0/0/0/0/0/0')
        pct = spread.get('percent', 0)
        lines.append(f"  • {nature} {ev} - {pct}%")
    
    lines.extend(["", "**Top Teammates:**"])
    for tm in p.get("team", [])[:6]:
        lines.append(f"  • {tm.get('pokemon', '?')} - {tm.get('percent', 0)}%")
    
    return "\n".join(lines)


async def get_meta_matchup_analysis_tool(
    pokemon: str,
    regulation: str = "F",
) -> str:
    """
    Analyze a Pokemon's position in the current meta.
    
    Shows how a Pokemon fits with the top meta threats
    and common team cores.
    
    Args:
        pokemon: Pokemon to analyze
        regulation: VGC regulation
    
    Returns:
        Meta positioning and synergy analysis
    """
    service = MetaService()
    
    try:
        raw_data = await service.fetch_meta(regulation, "1760")
    except Exception as e:
        return f"Error fetching data: {e}"
    
    # Find the Pokemon
    pokemon_lower = pokemon.lower()
    target = None
    for entry in raw_data:
        if entry.get("name", "").lower() == pokemon_lower:
            target = entry
            break
    
    if not target:
        return f"Pokemon '{pokemon}' not found in meta"
    
    # Get top 10 meta Pokemon
    top_meta = [p.get("name") for p in raw_data[:10]]
    teammates = [t.get("pokemon") for t in target.get("team", [])[:10]]
    
    # Find synergies with top meta
    synergies = [t for t in teammates if t in top_meta]
    
    lines = [
        f"**Meta Analysis: {target['name']}**",
        f"Rank: #{target.get('rank', '?')} | Usage: {target.get('percent', 0)}%",
        "",
        "**Synergies with Top Meta:**",
    ]
    
    if synergies:
        for s in synergies:
            lines.append(f"  ✓ Commonly paired with {s}")
    else:
        lines.append("  No common pairings with top 10 meta Pokemon")
    
    lines.extend([
        "",
        "**Best Teammates:**",
    ])
    
    for tm in target.get("team", [])[:5]:
        lines.append(f"  • {tm.get('pokemon', '?')} ({tm.get('percent', 0)}%)")
    
    return "\n".join(lines)


# Tool definitions for AI agent registration
META_TOOLS = [
    {
        "name": "get_meta_usage",
        "description": "Get top Pokemon in VGC meta with items, moves, and usage %.",
        "function": get_meta_usage_tool,
        "parameters": {
            "regulation": "string (optional) - VGC regulation, default 'F'",
            "limit": "int (optional) - Number of Pokemon, default 20",
        }
    },
    {
        "name": "get_pokemon_meta_details",
        "description": "Get complete meta stats for a Pokemon: items, moves, spreads, teammates.",
        "function": get_pokemon_meta_details_tool,
        "parameters": {
            "pokemon": "string - Pokemon name",
            "regulation": "string (optional) - VGC regulation",
        }
    },
    {
        "name": "get_meta_matchup_analysis",
        "description": "Analyze a Pokemon's position and synergies in the meta.",
        "function": get_meta_matchup_analysis_tool,
        "parameters": {
            "pokemon": "string - Pokemon to analyze",
            "regulation": "string (optional) - VGC regulation",
        }
    },
]
