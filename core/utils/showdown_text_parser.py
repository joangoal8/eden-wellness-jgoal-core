"""
Parser for Pokemon Showdown team exports and Pokepaste URLs.
"""
import re
import httpx
from typing import Literal

from core.schemas.team import PokemonSet, Stats

class ShowdownTextParser:
    """Parses Showdown text format into structured PokemonSet objects."""
    
    @staticmethod
    async def parse_url(url: str) -> list[PokemonSet]:
        """Fetch content from a Pokepaste/Showdown URL and parse it.
        
        Supports:
        - pokepast.es URLs (automatically fetches /raw endpoint)
        - Direct paste URLs returning plain text
        """
        async with httpx.AsyncClient(timeout=30.0) as client:
            fetch_url = url
            
            # pokepast.es: Use the /raw endpoint for clean text
            if "pokepast.es" in url:
                # Remove trailing slash if present
                url = url.rstrip("/")
                # Append /raw if not already present
                if not url.endswith("/raw"):
                    fetch_url = f"{url}/raw"
            
            response = await client.get(fetch_url, follow_redirects=True)
            response.raise_for_status()
            text = response.text
            
            # Normalize line endings (Windows CRLF -> LF)
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            
            return ShowdownTextParser.parse_text(text)

    @staticmethod
    def parse_text(text: str) -> list[PokemonSet]:
        """Parse raw Showdown export text."""
        sets = []
        # Split by double newlines or common separators
        raw_sets = re.split(r'\n\s*\n', text.strip())
        
        for raw_set in raw_sets:
            if not raw_set.strip():
                continue
            parsed_set = ShowdownTextParser._parse_single_set(raw_set)
            if parsed_set:
                sets.append(parsed_set)
        
        return sets

    @staticmethod
    def _parse_single_set(raw_text: str) -> PokemonSet | None:
        lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
        if not lines:
            return None
            
        # 1. Parse Header: Nickname (Species) @ Item
        header = lines[0]
        item = None
        species = ""
        nickname = None
        gender = None
        
        # Check for Item
        if "@" in header:
            header_parts = header.split("@")
            item = header_parts[1].strip()
            header = header_parts[0].strip()
            
        # Check for Gender
        gender_match = re.search(r'\s+\([MF]\)$', header)
        if gender_match:
            g_str = gender_match.group(0).strip()
            gender = g_str.replace("(", "").replace(")", "")
            header = header.replace(g_str, "").strip()
            
        # Check for Nickname and Species
        if "(" in header and header.endswith(")"):
            # Format: Nickname (Species)
            match = re.match(r'^(.*)\s+\((.*)\)$', header)
            if match:
                nickname = match.group(1).strip()
                species = match.group(2).strip()
            else:
                species = header # Fallback
        else:
            # Format: Species
            species = header
            
        # Initialize attributes
        ability = None
        level = 50
        shiny = False
        tera_type = None
        nature = None
        evs = Stats()
        ivs = Stats(hp=31, atk=31, def_=31, spa=31, spd=31, spe=31)
        moves = []
        
        # 2. Parse remaining lines
        for line in lines[1:]:
            # Moves
            if line.startswith("-") or line.startswith("~"):
                move = line[1:].strip()
                # Remove Hidden Power type if present e.g. "Hidden Power [Ice]" -> "Hidden Power"
                if "[" in move and "]" in move:
                    move = move.split("[")[0].strip()
                if len(moves) < 4:
                    moves.append(move)
                continue
                
            # Properties
            if ":" in line:
                key, value = line.split(":", 1)
                key = key.strip().lower()
                value = value.strip()
                
                if key == "ability":
                    ability = value
                elif key == "level":
                    try: 
                        level = int(value)
                    except ValueError: 
                        pass
                elif key == "shiny":
                    shiny = (value.lower() == "yes")
                elif key == "tera type":
                    tera_type = value
                elif key == "evs":
                    evs = ShowdownTextParser._parse_stats(value)
                elif key == "ivs":
                    ivs = ShowdownTextParser._parse_stats(value, is_ivs=True)
            
            # Nature
            elif "Nature" in line:
                nature = line.split("Nature")[0].strip()
                
        return PokemonSet(
            species=species,
            nickname=nickname,
            gender=gender, # type: ignore
            level=level,
            shiny=shiny,
            item=item,
            ability=ability,
            tera_type=tera_type,
            nature=nature,
            moves=moves,
            evs=evs,
            ivs=ivs
        )

    @staticmethod
    def _parse_stats(stats_str: str, is_ivs: bool = False) -> Stats:
        # For EVs, default is 0. For IVs, default is 31.
        if is_ivs:
            stats = Stats(hp=31, atk=31, def_=31, spa=31, spd=31, spe=31)
        else:
            stats = Stats()
            
        parts = stats_str.split("/")
        
        for part in parts:
            part = part.strip()
            # Expected format: "252 Atk"
            match = re.match(r'(\d+)\s+(HP|Atk|Def|SpA|SpD|Spe)', part, re.IGNORECASE)
            if match:
                val = int(match.group(1))
                stat_name = match.group(2).lower()
                
                if stat_name == "hp": stats.hp = val
                elif stat_name == "atk": stats.atk = val
                elif stat_name == "def": stats.def_ = val
                elif stat_name == "spa": stats.spa = val
                elif stat_name == "spd": stats.spd = val
                elif stat_name == "spe": stats.spe = val
                
        return stats
