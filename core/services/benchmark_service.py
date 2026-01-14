"""
Benchmark Service - Fetches and parses competitive VGC teams.

Sources:
- VGCPastes Repository Google Sheet
- Pokepaste URLs for detailed team data
"""
import re
import csv
import httpx
from io import StringIO
from datetime import datetime, date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.benchmark_teams import BenchmarkTeam


# Google Sheet CSV export URL template
SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&gid={gid}"

# Known regulations and their GIDs (tab IDs from Google Sheet)
REGULATION_GIDS = {
    "I": "972834435",    # SV Regulation I (Worlds 2025)
    "H": "1168048410",   # SV Regulation H
    "G": "418553327",    # SV Regulation G
    "F": "1837599752",   # SV Regulation F
}

SHEET_ID = "1axlwmzPA49rYkqXh7zHvAtSP-TKbM0ijGYBPRflLSWw"


class BenchmarkService:
    """Service for fetching and managing benchmark teams."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    # -------------------------------------------------------------------------
    # FETCH FROM GOOGLE SHEETS
    # -------------------------------------------------------------------------
    
    async def fetch_regulation_teams(
        self,
        regulation: str,
        months_back: int = 3,
    ) -> list[dict[str, Any]]:
        """
        Fetch teams for a regulation from Google Sheets.
        
        Args:
            regulation: Regulation letter (I, H, G, F)
            months_back: Only fetch teams from last N months
            
        Returns:
            List of parsed team dictionaries
        """
        gid = REGULATION_GIDS.get(regulation.upper())
        if not gid:
            raise ValueError(f"Unknown regulation: {regulation}")
        
        url = SHEET_CSV_URL.format(sheet_id=SHEET_ID, gid=gid)
        
        async with httpx.AsyncClient() as client:
            response = await client.get(url, timeout=30.0)
            response.raise_for_status()
        
        # Parse CSV
        teams = self._parse_csv(response.text, regulation)
        
        # Filter by date if specified
        if months_back > 0:
            cutoff_date = datetime.now().date()
            cutoff_date = cutoff_date.replace(
                month=cutoff_date.month - months_back if cutoff_date.month > months_back 
                else cutoff_date.month + 12 - months_back,
                year=cutoff_date.year if cutoff_date.month > months_back 
                else cutoff_date.year - 1
            )
            teams = [t for t in teams if t.get("date_shared") and t["date_shared"] >= cutoff_date]
        
        return teams
    
    def _parse_csv(self, csv_text: str, regulation: str) -> list[dict[str, Any]]:
        """Parse CSV text into team dictionaries."""
        teams = []
        reader = csv.reader(StringIO(csv_text))
        
        # Skip header rows (first 3 rows)
        for _ in range(3):
            next(reader, None)
        
        for row in reader:
            if len(row) < 25:  # Need at least up to column Y (Pokepaste)
                continue
            
            try:
                team = self._parse_row(row, regulation)
                if team:
                    teams.append(team)
            except Exception:
                continue  # Skip malformed rows
        
        return teams
    
    def _parse_row(self, row: list[str], regulation: str) -> dict[str, Any] | None:
        """Parse a single CSV row into a team dictionary.
        
        Actual column structure from VGCPastes:
        - Col 0: Team ID
        - Col 1: Team Description
        - Col 3: Full Name (Author)
        - Cols 5-22: Items for 6 Pokemon (col 7, 10, 13, 16, 19, 22)
        - Col 24: Pokepaste URL
        - Col 25: EVs (Yes/No)
        - Col 29: Date shared (e.g., "9 Dec 2025")
        - Col 30: Tournament
        - Cols 37-42: Pokemon names
        """
        # Column A: Team ID
        team_id = row[0].strip() if row[0] else None
        if not team_id:
            return None
        
        # Column B: Description
        description = row[1].strip() if len(row) > 1 else ""
        
        # Column D: Author name
        author = row[3].strip() if len(row) > 3 else "Unknown"
        
        # Items are in cols 7, 10, 13, 16, 19, 22
        item_cols = [7, 10, 13, 16, 19, 22]
        pokemon_items = []
        for col in item_cols:
            if len(row) > col and row[col].strip():
                pokemon_items.append(row[col].strip())
        
        # Column Y (index 24): Pokepaste URL
        pokepaste_url = row[24].strip() if len(row) > 24 else None
        if pokepaste_url and not pokepaste_url.startswith("http"):
            pokepaste_url = None
        
        # Column Z (index 25): Has EVs
        has_evs = row[25].strip().lower() == "yes" if len(row) > 25 else False
        
        # Column AD (index 29): Date shared (format: "9 Dec 2025")
        date_shared = None
        if len(row) > 29 and row[29].strip():
            date_str = row[29].strip()
            # Try various date formats
            for fmt in ["%d %b %Y", "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"]:
                try:
                    date_shared = datetime.strptime(date_str, fmt).date()
                    break
                except ValueError:
                    continue
        
        # Column AE (index 30): Tournament - but check if it looks like a tournament name
        tournament = None
        if len(row) > 30 and row[30].strip():
            potential_tournament = row[30].strip()
            # Skip if it's just "Video" or "-" or a link
            if potential_tournament not in ["Video", "-", ""] and not potential_tournament.startswith("http"):
                tournament = potential_tournament
        
        # Pokemon names are in cols 37-42
        pokemon_names = []
        for col in range(37, 43):
            if len(row) > col and row[col].strip():
                pokemon_names.append(row[col].strip())
        
        # Extract placement from description
        placement = self._extract_placement(description)
        
        return {
            "source_id": team_id,
            "regulation": regulation.upper(),
            "description": description,
            "author_name": author,
            "pokepaste_url": pokepaste_url,
            "pokemon_names": pokemon_names,
            "pokemon_items": pokemon_items,
            "has_ev_spreads": has_evs,
            "date_shared": date_shared,
            "tournament": tournament,
            "placement": placement,
        }
    
    def _extract_placement(self, description: str) -> str | None:
        """Extract placement from team description."""
        desc_lower = description.lower()
        
        if "champion" in desc_lower or "1st" in desc_lower:
            return "1st"
        elif "runner" in desc_lower or "2nd" in desc_lower:
            return "2nd"
        elif "top 4" in desc_lower or "3rd" in desc_lower or "4th" in desc_lower:
            return "Top 4"
        elif "top 8" in desc_lower:
            return "Top 8"
        elif "top 16" in desc_lower:
            return "Top 16"
        elif "top 32" in desc_lower:
            return "Top 32"
        
        return None
    
    # -------------------------------------------------------------------------
    # POKEPASTE PARSING
    # -------------------------------------------------------------------------
    
    async def parse_pokepaste(self, url: str) -> list[dict[str, Any]]:
        """
        Parse a Pokepaste URL to extract full team details.
        
        Returns list of 6 Pokemon with moves, abilities, items, EVs, etc.
        """
        if not url:
            return []
        
        # Convert to raw text URL
        if "pokepast.es" in url:
            raw_url = url.rstrip("/") + "/raw"
        else:
            raw_url = url
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(raw_url, timeout=10.0, follow_redirects=True)
                response.raise_for_status()
            
            return self._parse_pokepaste_text(response.text)
        except Exception:
            return []
    
    def _parse_pokepaste_text(self, text: str) -> list[dict[str, Any]]:
        """Parse Pokepaste raw text format."""
        pokemon_list = []
        
        # Split by double newlines (Pokemon separator)
        blocks = text.strip().split("\n\n")
        
        for block in blocks:
            if not block.strip():
                continue
            
            pokemon = self._parse_pokemon_block(block)
            if pokemon:
                pokemon_list.append(pokemon)
        
        return pokemon_list[:6]  # Max 6 Pokemon
    
    def _parse_pokemon_block(self, block: str) -> dict[str, Any] | None:
        """Parse a single Pokemon block from Pokepaste."""
        lines = [l.strip() for l in block.strip().split("\n") if l.strip()]
        
        if not lines:
            return None
        
        pokemon = {
            "species": "",
            "nickname": None,
            "item": None,
            "ability": None,
            "tera_type": None,
            "nature": None,
            "evs": {},
            "ivs": {},
            "moves": [],
        }
        
        # First line: Name (Nickname) @ Item or Name @ Item
        first_line = lines[0]
        
        # Extract item
        if " @ " in first_line:
            parts = first_line.split(" @ ")
            name_part = parts[0].strip()
            pokemon["item"] = parts[1].strip()
        else:
            name_part = first_line.strip()
        
        # Extract nickname and species
        if "(" in name_part and ")" in name_part:
            # Either "Nickname (Species)" or "Species (F)" for gender
            match = re.match(r"(.+?)\s*\((.+?)\)", name_part)
            if match:
                first, second = match.groups()
                # Check if second is gender
                if second in ("M", "F"):
                    pokemon["species"] = first.strip()
                else:
                    pokemon["nickname"] = first.strip()
                    pokemon["species"] = second.strip()
        else:
            pokemon["species"] = name_part.strip()
        
        # Parse remaining lines
        for line in lines[1:]:
            if line.startswith("Ability:"):
                pokemon["ability"] = line.replace("Ability:", "").strip()
            elif line.startswith("Tera Type:"):
                pokemon["tera_type"] = line.replace("Tera Type:", "").strip()
            elif line.startswith("EVs:"):
                pokemon["evs"] = self._parse_stats(line.replace("EVs:", ""))
            elif line.startswith("IVs:"):
                pokemon["ivs"] = self._parse_stats(line.replace("IVs:", ""))
            elif line.endswith("Nature"):
                pokemon["nature"] = line.replace("Nature", "").strip()
            elif line.startswith("- "):
                pokemon["moves"].append(line[2:].strip())
        
        return pokemon if pokemon["species"] else None
    
    def _parse_stats(self, stat_string: str) -> dict[str, int]:
        """Parse EV/IV string like '252 HP / 4 Def / 252 SpA'."""
        stats = {}
        parts = stat_string.split("/")
        
        for part in parts:
            part = part.strip()
            match = re.match(r"(\d+)\s+(\w+)", part)
            if match:
                value, stat = match.groups()
                stats[stat] = int(value)
        
        return stats
    
    # -------------------------------------------------------------------------
    # DATABASE OPERATIONS
    # -------------------------------------------------------------------------
    
    async def sync_regulation(
        self,
        regulation: str,
        months_back: int = 3,
        parse_pokepastes: bool = False,
    ) -> dict[str, int]:
        """
        Sync teams for a regulation from Google Sheets to database.
        
        Args:
            regulation: Regulation letter (I, H, G, F)
            months_back: Only sync teams from last N months
            parse_pokepastes: If True, also fetch and parse Pokepaste URLs
            
        Returns:
            Counts of created, updated, and skipped teams
        """
        teams_data = await self.fetch_regulation_teams(regulation, months_back)
        
        created = 0
        updated = 0
        skipped = 0
        
        for team_data in teams_data:
            try:
                # Check if team exists
                result = await self.session.execute(
                    select(BenchmarkTeam).where(
                        BenchmarkTeam.source_id == team_data["source_id"]
                    )
                )
                existing = result.scalar_one_or_none()
                
                if existing:
                    # Update existing
                    for key, value in team_data.items():
                        if hasattr(existing, key):
                            setattr(existing, key, value)
                    existing.updated_at = datetime.utcnow()
                    updated += 1
                else:
                    # Create new
                    team = BenchmarkTeam(
                        source_id=team_data["source_id"],
                        source_name="vgcpastes",
                        regulation=team_data["regulation"],
                        format="gen9vgc2025",
                        description=team_data["description"],
                        author_name=team_data["author_name"],
                        pokepaste_url=team_data["pokepaste_url"],
                        tournament=team_data["tournament"],
                        placement=team_data["placement"],
                        date_shared=team_data["date_shared"],
                        pokemon_names=team_data["pokemon_names"],
                        pokemon_items=team_data["pokemon_items"],
                        has_ev_spreads=team_data["has_ev_spreads"],
                    )
                    
                    # Optionally parse Pokepaste
                    if parse_pokepastes and team_data["pokepaste_url"]:
                        team.pokemon_details = await self.parse_pokepaste(
                            team_data["pokepaste_url"]
                        )
                    
                    self.session.add(team)
                    created += 1
                    
            except Exception:
                skipped += 1
        
        await self.session.commit()
        
        return {
            "created": created,
            "updated": updated,
            "skipped": skipped,
            "total": len(teams_data),
        }
    
    async def get_teams(
        self,
        regulation: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[BenchmarkTeam]:
        """Get benchmark teams for a regulation."""
        query = (
            select(BenchmarkTeam)
            .where(BenchmarkTeam.regulation == regulation.upper())
            .order_by(BenchmarkTeam.date_shared.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(query)
        return result.scalars().all()
    
    async def get_team_by_id(self, team_id: str) -> BenchmarkTeam | None:
        """Get a single benchmark team by source ID."""
        result = await self.session.execute(
            select(BenchmarkTeam).where(BenchmarkTeam.source_id == team_id)
        )
        return result.scalar_one_or_none()
    
    async def count_teams(self, regulation: str) -> int:
        """Count teams for a regulation."""
        from sqlalchemy import func
        result = await self.session.execute(
            select(func.count(BenchmarkTeam.id))
            .where(BenchmarkTeam.regulation == regulation.upper())
        )
        return result.scalar() or 0
