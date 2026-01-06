"""
Pokémon Showdown replay parser.
Fetches and parses replay data from replay.pokemonshowdown.com.

Extracts:
- Complete team sheets (items, abilities, moves, Tera types)
- Battle leads
- Turn-by-turn events
- Analytics
"""
import re
from dataclasses import dataclass, field
from typing import Any

import httpx


@dataclass
class ParsedPokemon:
    """Complete Pokémon data from team sheet."""
    species: str
    item: str | None = None
    ability: str | None = None
    moves: list[str] = field(default_factory=list)
    tera_type: str | None = None
    level: int = 50
    gender: str | None = None  # M, F, or None


@dataclass
class ParsedPlayer:
    """Parsed player data from replay."""
    name: str
    team: list[ParsedPokemon] = field(default_factory=list)
    leads: list[str] = field(default_factory=list)  # Species that were led with
    brought: list[str] = field(default_factory=list)  # All 4 Pokémon brought to battle


@dataclass
class TurnEvent:
    """Single event within a turn."""
    event_type: str
    player: str | None = None  # 'p1' or 'p2'
    pokemon: str | None = None
    target: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    raw_line: str = ""


@dataclass
class TurnLog:
    """Complete log for a single turn."""
    turn_number: int
    events: list[TurnEvent] = field(default_factory=list)


@dataclass
class ParsedReplay:
    """Complete parsed replay data."""
    showdown_id: str
    format: str
    p1: ParsedPlayer
    p2: ParsedPlayer
    winner: str | None  # 'p1', 'p2', or None (tie/forfeit unclear)
    turns: int
    turn_logs: list[TurnLog] = field(default_factory=list)
    analytics: dict[str, Any] = field(default_factory=dict)
    rating_change: dict[str, int] = field(default_factory=dict)


class ShowdownParser:
    """Service for fetching and parsing Pokémon Showdown replays."""
    
    BASE_URL = "https://replay.pokemonshowdown.com"
    
    def __init__(self):
        self.client = httpx.AsyncClient(timeout=30.0)
    
    async def close(self):
        await self.client.aclose()
    
    def extract_replay_id(self, url: str) -> str:
        """Extract replay ID from URL."""
        if url.startswith(self.BASE_URL):
            url = url.replace(self.BASE_URL, "").lstrip("/")
        return url.rstrip("/").replace(".json", "")
    
    async def fetch_replay(self, url: str) -> dict[str, Any]:
        """Fetch replay JSON from Showdown."""
        replay_id = self.extract_replay_id(url)
        json_url = f"{self.BASE_URL}/{replay_id}.json"
        
        response = await self.client.get(json_url)
        response.raise_for_status()
        return response.json()
    
    async def parse(self, url: str) -> ParsedReplay:
        """Fetch and parse a Showdown replay."""
        data = await self.fetch_replay(url)
        
        replay_id = self.extract_replay_id(url)
        format_name = data.get("format", data.get("formatid", "unknown"))
        log = data.get("log", "")
        
        # Handle player names (try root keys first, then 'players' list/dict)
        p1_name = data.get("p1")
        p2_name = data.get("p2")
        
        if not p1_name and "players" in data:
             players = data["players"]
             if isinstance(players, list) and len(players) >= 2:
                 p1_name = players[0]
                 p2_name = players[1]
        
        # Initialize players
        p1 = ParsedPlayer(name=p1_name or "Player 1")
        p2 = ParsedPlayer(name=p2_name or "Player 2")
        
        # Parse the battle log
        self._parse_log(log, p1, p2)
        
        # Parse turn logs
        turn_logs = self._parse_turn_logs(log, p1, p2)
        
        # Determine winner
        winner = self._determine_winner(log, p1, p2)
        
        # Calculate analytics
        analytics = self._calculate_analytics(turn_logs, p1, p2)
        
        # Parse rating changes
        rating_change = self._parse_rating_changes(log)
        
        return ParsedReplay(
            showdown_id=replay_id,
            format=format_name,
            p1=p1,
            p2=p2,
            winner=winner,
            turns=len(turn_logs),
            turn_logs=turn_logs,
            analytics=analytics,
            rating_change=rating_change,
        )
    
    def _parse_log(self, log: str, p1: ParsedPlayer, p2: ParsedPlayer) -> None:
        """Parse the log to extract team sheets and leads."""
        
        for line in log.split("\n"):
            if not line.startswith("|"):
                continue
            
            # Special handling for showteam to preserve internal pipes
            if line.startswith("|showteam|"):
                parts = line.split("|", 3)
                if len(parts) >= 4:
                    player = parts[2]
                    team_data = parts[3]
                    
                    player_obj = p1 if player == "p1" else p2
                    player_obj.team = self._parse_showteam(team_data)
                continue
            
            parts = line.split("|")
            if len(parts) < 2:
                continue
            
            event_type = parts[1]
            
            # Parse team preview Pokemon (backup if no showteam)
            if event_type == "poke" and len(parts) >= 4:
                player = parts[2]
                pokemon_info = parts[3]
                
                player_obj = p1 if player == "p1" else p2
                
                # Only add if team not already populated from showteam
                if not player_obj.team:
                    species = self._parse_poke_line(pokemon_info)
                    if species:
                        player_obj.team.append(ParsedPokemon(species=species))
    
    def _parse_showteam(self, team_data: str) -> list[ParsedPokemon]:
        """Parse the |showteam| format to extract complete team info."""
        pokemonList = []
        
        # Split by ] to get individual Pokemon
        pokemon_entries = team_data.split("]")
        
        for entry in pokemon_entries:
            if not entry.strip():
                continue
            
            pokemon = self._parse_pokemon_entry(entry)
            if pokemon:
                pokemonList.append(pokemon)
        
        return pokemonList
    
    def _parse_pokemon_entry(self, entry: str) -> ParsedPokemon | None:
        """Parse a single Pokemon entry from showteam format.
        
        Format: Species||Item|Ability|Move1,Move2,Move3,Move4|...|||Gender|||Level|...,Tera
        Example: Incineroar||SitrusBerry|Intimidate|FlareBlitz,FakeOut,KnockOff,PartingShot|||F|||50|,,,,,Ghost
        """
        parts = entry.split("|")
        
        if len(parts) < 4:
            return None
        
        species = parts[0].strip()
        if not species:
            return None
        
        # Parse item (index 2)
        item = self._format_name(parts[2]) if len(parts) > 2 and parts[2] else None
        
        # Parse ability (index 3)
        ability = self._format_name(parts[3]) if len(parts) > 3 and parts[3] else None
        
        # Parse moves (index 4)
        moves = []
        if len(parts) > 4 and parts[4]:
            move_str = parts[4]
            moves = [self._format_name(m) for m in move_str.split(",") if m]
        
        # Parse gender (index 7)
        gender = parts[7] if len(parts) > 7 and parts[7] in ["M", "F"] else None
        
        # Parse level (index 10)
        level = 50
        if len(parts) > 10 and parts[10]:
            try:
                level = int(parts[10])
            except ValueError:
                level = 50
        
        # Parse Tera type (last element after the last comma in the remaining data)
        tera_type = None
        if len(parts) > 11 and parts[11]:
            # Format is typically: ,,,,,TeraType
            tera_data = parts[11]
            if "," in tera_data:
                tera_parts = tera_data.split(",")
                tera_type = tera_parts[-1] if tera_parts[-1] else None
            else:
                tera_type = tera_data
        
        return ParsedPokemon(
            species=species,
            item=item,
            ability=ability,
            moves=moves,
            tera_type=tera_type,
            level=level,
            gender=gender,
        )
    
    def _parse_poke_line(self, info: str) -> str | None:
        """Parse |poke| line to extract species name."""
        # Format: "Incineroar, L50, F" or "Urshifu-*, L50, M"
        parts = info.split(",")
        if parts:
            return parts[0].strip()
        return None
    
    def _parse_turn_logs(self, log: str, p1: ParsedPlayer, p2: ParsedPlayer) -> list[TurnLog]:
        """Parse complete turn-by-turn battle log with enhanced tracking."""
        turn_logs: list[TurnLog] = []
        current_turn = TurnLog(turn_number=0)
        
        # Track which Pokemon were brought and leads
        p1_brought: set[str] = set()
        p2_brought: set[str] = set()
        leads_captured = False
        
        # Track current active Pokemon per slot (for switch "from" tracking)
        # Keys: "p1a", "p1b", "p2a", "p2b"
        active_pokemon: dict[str, str] = {}
        
        # Track current HP per Pokemon (for damage calculation)
        # Keys: "p1:PokemonName", "p2:PokemonName"
        pokemon_hp: dict[str, int] = {}
        
        for line in log.split("\n"):
            if not line.startswith("|"):
                continue
            
            parts = line.split("|")
            if len(parts) < 2:
                continue
            
            event_type = parts[1]
            
            # New turn
            if event_type == "turn":
                if current_turn.events:
                    turn_logs.append(current_turn)
                turn_num = int(parts[2]) if len(parts) > 2 else len(turn_logs) + 1
                current_turn = TurnLog(turn_number=turn_num)
                leads_captured = True  # After turn 1, leads are captured
                continue
            
            # Parse events with enhanced tracking
            event = self._parse_event_enhanced(
                event_type, parts, line, active_pokemon, pokemon_hp
            )
            if event:
                current_turn.events.append(event)
                
                # Track Pokemon brought to battle
                if event.event_type == "switch":
                    species = event.pokemon
                    if species:
                        if event.player == "p1":
                            p1_brought.add(species)
                            if not leads_captured and len(p1.leads) < 2:
                                p1.leads.append(species)
                        elif event.player == "p2":
                            p2_brought.add(species)
                            if not leads_captured and len(p2.leads) < 2:
                                p2.leads.append(species)
        
        # Add final turn if has events
        if current_turn.events:
            turn_logs.append(current_turn)
        
        # Set brought Pokemon
        p1.brought = list(p1_brought)
        p2.brought = list(p2_brought)
        
        return turn_logs
    
    def _parse_event_enhanced(
        self, 
        event_type: str, 
        parts: list[str], 
        raw_line: str,
        active_pokemon: dict[str, str],
        pokemon_hp: dict[str, int]
    ) -> TurnEvent | None:
        """Parse a single battle event with enhanced tracking."""
        
        if event_type == "switch" or event_type == "drag":
            if len(parts) >= 4:
                player_slot = parts[2]  # e.g., "p1a: Incineroar" or "p2b: Urshifu"
                pokemon_details = parts[3]
                
                # Extract slot key (p1a, p1b, p2a, p2b)
                slot_key = player_slot.split(":")[0].strip() if ":" in player_slot else player_slot[:3]
                player = "p1" if slot_key.startswith("p1") else "p2"
                
                # Get what Pokemon was previously in this slot (the one being withdrawn)
                from_pokemon = active_pokemon.get(slot_key)
                
                species = self._extract_species(pokemon_details)
                hp = parts[4] if len(parts) > 4 else None
                
                # Update active Pokemon tracker
                active_pokemon[slot_key] = species
                
                # Initialize HP for new Pokemon
                hp_key = f"{player}:{species}"
                pokemon_hp[hp_key] = 100
                
                return TurnEvent(
                    event_type="switch",
                    player=player,
                    pokemon=species,
                    details={
                        "hp": hp,
                        "from_pokemon": from_pokemon,  # The Pokemon that was withdrawn
                        "slot": slot_key[-1] if len(slot_key) > 2 else "a",  # a or b
                    },
                    raw_line=raw_line,
                )
        
        elif event_type == "move":
            if len(parts) >= 4:
                player_slot = parts[2]
                move_name = parts[3]
                target_slot = parts[4] if len(parts) > 4 else None
                
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                target = self._extract_species_from_slot(target_slot) if target_slot else None
                
                return TurnEvent(
                    event_type="move",
                    player=player,
                    pokemon=pokemon,
                    target=target,
                    details={"move": move_name},
                    raw_line=raw_line,
                )
        
        elif event_type == "-damage":
            if len(parts) >= 4:
                player_slot = parts[2]
                hp_status = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                # Parse current HP percentage
                current_hp_percent = self._parse_hp(hp_status)
                
                # Calculate damage dealt
                hp_key = f"{player}:{pokemon}"
                previous_hp = pokemon_hp.get(hp_key, 100)
                damage_dealt = previous_hp - current_hp_percent
                
                # Update HP tracker
                pokemon_hp[hp_key] = current_hp_percent
                
                # Try to find source (from additional parts)
                source = None
                if len(parts) > 4:
                    source_info = parts[4]
                    if source_info.startswith("[from]"):
                        source = source_info.replace("[from]", "").strip()
                
                return TurnEvent(
                    event_type="damage",
                    player=player,
                    pokemon=pokemon,
                    details={
                        "hp": hp_status,
                        "hp_percent": current_hp_percent,
                        "damage_dealt": damage_dealt,  # NEW: How much damage was dealt
                        "source": source,
                    },
                    raw_line=raw_line,
                )
        
        elif event_type == "faint":
            if len(parts) >= 3:
                player_slot = parts[2]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                # Update HP to 0
                hp_key = f"{player}:{pokemon}"
                pokemon_hp[hp_key] = 0
                
                return TurnEvent(
                    event_type="faint",
                    player=player,
                    pokemon=pokemon,
                    raw_line=raw_line,
                )
        
        elif event_type == "-terastallize":
            if len(parts) >= 4:
                player_slot = parts[2]
                tera_type = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="terastallize",
                    player=player,
                    pokemon=pokemon,
                    details={"tera_type": tera_type},
                    raw_line=raw_line,
                )
        
        elif event_type == "-ability":
            if len(parts) >= 4:
                player_slot = parts[2]
                ability = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="ability",
                    player=player,
                    pokemon=pokemon,
                    details={"ability": ability},
                    raw_line=raw_line,
                )
        
        elif event_type == "-weather":
            weather = parts[2] if len(parts) > 2 else None
            return TurnEvent(
                event_type="weather",
                details={"weather": weather},
                raw_line=raw_line,
            )
        
        elif event_type == "-enditem":
            if len(parts) >= 4:
                player_slot = parts[2]
                item = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="item_consumed",
                    player=player,
                    pokemon=pokemon,
                    details={"item": item},
                    raw_line=raw_line,
                )
        
        elif event_type == "-crit":
            if len(parts) >= 3:
                player_slot = parts[2]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="critical_hit",
                    player=player,
                    pokemon=pokemon,
                    raw_line=raw_line,
                )
        
        elif event_type == "-heal":
            if len(parts) >= 4:
                player_slot = parts[2]
                hp_status = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                # Parse current HP percentage
                current_hp_percent = self._parse_hp(hp_status)
                
                # Calculate HP recovered
                hp_key = f"{player}:{pokemon}"
                previous_hp = pokemon_hp.get(hp_key, 0)
                hp_recovered = current_hp_percent - previous_hp
                
                # Update HP tracker
                pokemon_hp[hp_key] = current_hp_percent
                
                source = parts[4] if len(parts) > 4 else None
                
                return TurnEvent(
                    event_type="heal",
                    player=player,
                    pokemon=pokemon,
                    details={
                        "hp": hp_status, 
                        "hp_percent": current_hp_percent,
                        "hp_recovered": hp_recovered,  # NEW: How much HP was recovered
                        "source": source
                    },
                    raw_line=raw_line,
                )
        
        return None
    
    def _parse_event(self, event_type: str, parts: list[str], raw_line: str) -> TurnEvent | None:
        """Parse a single battle event."""
        
        if event_type == "switch" or event_type == "drag":
            if len(parts) >= 4:
                player_slot = parts[2]
                pokemon_details = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                species = self._extract_species(pokemon_details)
                hp = parts[4] if len(parts) > 4 else None
                
                return TurnEvent(
                    event_type="switch",
                    player=player,
                    pokemon=species,
                    details={"hp": hp},
                    raw_line=raw_line,
                )
        
        elif event_type == "move":
            if len(parts) >= 4:
                player_slot = parts[2]
                move_name = parts[3]
                target_slot = parts[4] if len(parts) > 4 else None
                
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                target = self._extract_species_from_slot(target_slot) if target_slot else None
                
                return TurnEvent(
                    event_type="move",
                    player=player,
                    pokemon=pokemon,
                    target=target,
                    details={"move": move_name},
                    raw_line=raw_line,
                )
        
        elif event_type == "-damage":
            if len(parts) >= 4:
                player_slot = parts[2]
                hp_status = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                # Parse HP (format: "72/100" or "0 fnt")
                hp_percent = self._parse_hp(hp_status)
                
                return TurnEvent(
                    event_type="damage",
                    player=player,
                    pokemon=pokemon,
                    details={"hp": hp_status, "hp_percent": hp_percent},
                    raw_line=raw_line,
                )
        
        elif event_type == "faint":
            if len(parts) >= 3:
                player_slot = parts[2]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="faint",
                    player=player,
                    pokemon=pokemon,
                    raw_line=raw_line,
                )
        
        elif event_type == "-terastallize":
            if len(parts) >= 4:
                player_slot = parts[2]
                tera_type = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="terastallize",
                    player=player,
                    pokemon=pokemon,
                    details={"tera_type": tera_type},
                    raw_line=raw_line,
                )
        
        elif event_type == "-ability":
            if len(parts) >= 4:
                player_slot = parts[2]
                ability = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="ability",
                    player=player,
                    pokemon=pokemon,
                    details={"ability": ability},
                    raw_line=raw_line,
                )
        
        elif event_type == "-weather":
            weather = parts[2] if len(parts) > 2 else None
            return TurnEvent(
                event_type="weather",
                details={"weather": weather},
                raw_line=raw_line,
            )
        
        elif event_type == "-enditem":
            if len(parts) >= 4:
                player_slot = parts[2]
                item = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="item_consumed",
                    player=player,
                    pokemon=pokemon,
                    details={"item": item},
                    raw_line=raw_line,
                )
        
        elif event_type == "-crit":
            if len(parts) >= 3:
                player_slot = parts[2]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                
                return TurnEvent(
                    event_type="critical_hit",
                    player=player,
                    pokemon=pokemon,
                    raw_line=raw_line,
                )
        
        elif event_type == "-heal":
            if len(parts) >= 4:
                player_slot = parts[2]
                hp_status = parts[3]
                player = "p1" if player_slot.startswith("p1") else "p2"
                pokemon = self._extract_species_from_slot(player_slot)
                source = parts[4] if len(parts) > 4 else None
                
                return TurnEvent(
                    event_type="heal",
                    player=player,
                    pokemon=pokemon,
                    details={"hp": hp_status, "source": source},
                    raw_line=raw_line,
                )
        
        return None
    
    def _determine_winner(self, log: str, p1: ParsedPlayer, p2: ParsedPlayer) -> str | None:
        """Determine the winner from the log."""
        for line in log.split("\n"):
            if line.startswith("|win|"):
                winner_name = line.split("|")[2]
                if winner_name == p1.name:
                    return "p1"
                elif winner_name == p2.name:
                    return "p2"
        return None
    
    def _parse_rating_changes(self, log: str) -> dict[str, int]:
        """Parse rating changes from the log."""
        changes = {}
        for line in log.split("\n"):
            if "rating:" in line.lower():
                # Try to extract rating change
                match = re.search(r"(\d+)\s*→\s*(\d+)", line)
                if match:
                    before, after = int(match.group(1)), int(match.group(2))
                    change = after - before
                    if "p1" in line.lower() or changes.get("p1") is None:
                        if "p1" not in changes:
                            changes["p1"] = change
                        else:
                            changes["p2"] = change
        return changes
    
    def _calculate_analytics(
        self, turn_logs: list[TurnLog], p1: ParsedPlayer, p2: ParsedPlayer
    ) -> dict[str, Any]:
        """Calculate post-battle analytics."""
        
        p1_faints = 0
        p2_faints = 0
        p1_tera: dict[str, str] = {}
        p2_tera: dict[str, str] = {}
        moves_used: dict[str, list[str]] = {}
        
        for turn in turn_logs:
            for event in turn.events:
                if event.event_type == "faint":
                    if event.player == "p1":
                        p1_faints += 1
                    else:
                        p2_faints += 1
                
                elif event.event_type == "terastallize":
                    tera_dict = p1_tera if event.player == "p1" else p2_tera
                    if event.pokemon:
                        tera_dict[event.pokemon] = event.details.get("tera_type", "Unknown")
                
                elif event.event_type == "move":
                    if event.pokemon:
                        key = f"{event.player}:{event.pokemon}"
                        if key not in moves_used:
                            moves_used[key] = []
                        move = event.details.get("move")
                        if move and move not in moves_used[key]:
                            moves_used[key].append(move)
        
        return {
            "p1_faints": p1_faints,
            "p2_faints": p2_faints,
            "p1_remaining": len(p1.brought) - p1_faints,
            "p2_remaining": len(p2.brought) - p2_faints,
            "p1_tera": p1_tera,
            "p2_tera": p2_tera,
            "moves_used": moves_used,
        }
    
    def _extract_species(self, details: str) -> str:
        """Extract species from details like 'Incineroar, L50, M'."""
        parts = details.split(",")
        return parts[0].strip() if parts else ""
    
    def _extract_species_from_slot(self, slot: str) -> str:
        """Extract species from slot like 'p1a: Incineroar'."""
        if ":" in slot:
            return slot.split(":")[1].strip()
        return slot
    
    def _parse_hp(self, hp_status: str) -> int:
        """Parse HP string to percentage."""
        if "fnt" in hp_status:
            return 0
        if "/" in hp_status:
            current, max_hp = hp_status.split("/")
            try:
                return int(int(current) / int(max_hp.split()[0]) * 100)
            except (ValueError, ZeroDivisionError):
                return 0
        return 100
    
    def _format_name(self, name: str) -> str:
        """Format camelCase/PascalCase names to readable format."""
        # Insert spaces before capital letters
        formatted = re.sub(r'([a-z])([A-Z])', r'\1 \2', name)
        return formatted
    
    def to_dict(self, parsed: ParsedReplay) -> dict[str, Any]:
        """Convert parsed replay to dictionary for API response."""
        return {
            "showdown_id": parsed.showdown_id,
            "format": parsed.format,
            "players": {
                "p1": self._player_to_dict(parsed.p1),
                "p2": self._player_to_dict(parsed.p2),
            },
            "winner": parsed.winner,
            "turns": parsed.turns,
            "turn_logs": [self._turn_to_dict(t) for t in parsed.turn_logs],
            "analytics": parsed.analytics,
            "rating_change": parsed.rating_change,
        }
    
    def _player_to_dict(self, player: ParsedPlayer) -> dict[str, Any]:
        """Convert player to dictionary."""
        return {
            "name": player.name,
            "team": [
                {
                    "species": p.species,
                    "item": p.item,
                    "ability": p.ability,
                    "moves": p.moves,
                    "tera_type": p.tera_type,
                    "level": p.level,
                    "gender": p.gender,
                }
                for p in player.team
            ],
            "leads": player.leads,
            "brought": player.brought,
        }
    
    def _turn_to_dict(self, turn: TurnLog) -> dict[str, Any]:
        """Convert turn log to dictionary."""
        return {
            "turn": turn.turn_number,
            "events": [
                {
                    "type": e.event_type,
                    "player": e.player,
                    "pokemon": e.pokemon,
                    "target": e.target,
                    "details": e.details,
                }
                for e in turn.events
            ],
        }
