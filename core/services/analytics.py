"""
Analytics service for calculating statistics from replays.
"""
from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models.replay import Replay
from core.schemas.analytics import (
    AnalyticsSummary,
    LeadUsage,
    MatchupAnalysis,
    OpponentLead,
    TeraUsage,
    CommonPartner,
)


class AnalyticsService:
    """Service for calculating analytics from stored replays."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def get_summary(self, user_id: str, format_filter: str | None = None, team_id: str | None = None) -> AnalyticsSummary:
        """Calculate aggregate statistics for a user's replays, optionally filtered by team."""
        # Build base query
        query = select(Replay).where(Replay.user_id == user_id)
        if format_filter:
            query = query.where(Replay.format.ilike(f"%{format_filter}%"))
        if team_id:
            query = query.where(Replay.team_id == team_id)
        
        result = await self.session.execute(query)
        replays = result.scalars().all()
        
        if not replays:
            return AnalyticsSummary(
                total_replays=0,
                win_rate=0.0,
                wins=0,
                losses=0,
                avg_turns=0.0,
                most_used_leads=[],
                opponent_leads_seen=[],
                tera_usage=[],
            )
        
        total = len(replays)
        wins = 0
        valid_replays = 0
        
        # Calculate lead usage (respecting player perspective)
        lead_counts: Counter[str] = Counter()
        lead_wins: Counter[str] = Counter()
        opponent_lead_counts: Counter[str] = Counter()
        tera_counts: Counter[tuple[str, str]] = Counter()
        total_turns = 0
        
        for replay in replays:
            # Determine perspective - try explicit, then infer from player_name
            perspective = replay.player_perspective
            
            if not perspective and replay.player_name:
                player_lower = replay.player_name.lower().strip()
                p1_lower = replay.p1_name.lower().strip() if replay.p1_name else ""
                p2_lower = replay.p2_name.lower().strip() if replay.p2_name else ""
                
                if player_lower == p1_lower or player_lower in p1_lower or p1_lower in player_lower:
                    perspective = "p1"
                elif player_lower == p2_lower or player_lower in p2_lower or p2_lower in player_lower:
                    perspective = "p2"
            
            # Skip if we can't determine perspective (would corrupt stats)
            if not perspective:
                continue
            
            valid_replays += 1
            total_turns += replay.turns
            
            # Determine my leads, opponent leads, my team based on perspective
            if perspective == "p1":
                my_leads = replay.p1_leads or []
                opp_leads = replay.p2_leads or []
                my_team = replay.p1_team or []
                won = replay.winner == "p1"
            else:
                my_leads = replay.p2_leads or []
                opp_leads = replay.p1_leads or []
                my_team = replay.p2_team or []
                won = replay.winner == "p2"
            
            if won:
                wins += 1
            
            # Count my leads
            for lead in my_leads:
                lead_counts[lead] += 1
                if won:
                    lead_wins[lead] += 1
            
            # Count opponent leads
            for lead in opp_leads:
                opponent_lead_counts[lead] += 1
            
            # Count Tera usage from my team
            for pokemon in my_team:
                if isinstance(pokemon, dict) and pokemon.get("tera_type"):
                    tera_counts[(pokemon["species"], pokemon["tera_type"])] += 1
        
        # Calculate stats
        losses = valid_replays - wins
        win_rate = (wins / valid_replays * 100) if valid_replays > 0 else 0.0
        avg_turns = total_turns / valid_replays if valid_replays > 0 else 0.0
        
        most_used_leads = [
            LeadUsage(
                pokemon=pokemon,
                count=count,
                win_rate=(lead_wins[pokemon] / count * 100) if count > 0 else 0.0
            )
            for pokemon, count in lead_counts.most_common(10)
        ]
        
        opponent_leads_seen = [
            OpponentLead(pokemon=pokemon, count=count)
            for pokemon, count in opponent_lead_counts.most_common(10)
        ]
        
        tera_usage = [
            TeraUsage(pokemon=pokemon, type=tera_type, count=count)
            for (pokemon, tera_type), count in tera_counts.most_common(10)
        ]
        
        return AnalyticsSummary(
            total_replays=valid_replays,  # Only count replays with valid perspective
            win_rate=round(win_rate, 1),
            wins=wins,
            losses=losses,
            avg_turns=round(avg_turns, 1),
            most_used_leads=most_used_leads,
            opponent_leads_seen=opponent_leads_seen,
            tera_usage=tera_usage,
        )
    
    async def get_matchup(self, user_id: str, pokemon: str) -> MatchupAnalysis:
        """Analyze performance against a specific Pokémon."""
        query = select(Replay).where(Replay.user_id == user_id)
        result = await self.session.execute(query)
        replays = result.scalars().all()
        
        matching_replays = []
        
        for replay in replays:
            # Determine perspective
            perspective = replay.player_perspective
            
            if not perspective and replay.player_name:
                player_lower = replay.player_name.lower().strip()
                p1_lower = replay.p1_name.lower().strip() if replay.p1_name else ""
                p2_lower = replay.p2_name.lower().strip() if replay.p2_name else ""
                
                if player_lower == p1_lower or player_lower in p1_lower or p1_lower in player_lower:
                    perspective = "p1"
                elif player_lower == p2_lower or player_lower in p2_lower or p2_lower in player_lower:
                    perspective = "p2"
            
            if not perspective:
                continue
            
            # Get opponent team based on perspective
            opp_team = replay.p2_team if perspective == "p1" else replay.p1_team
            
            # Check if opponent had this Pokemon
            if any(
                isinstance(p, dict) and p.get("species", "").lower() == pokemon.lower()
                for p in opp_team
            ):
                matching_replays.append((replay, perspective))
        
        if not matching_replays:
            return MatchupAnalysis(
                against=pokemon,
                games=0,
                win_rate=0.0,
                my_leads_when_facing=[],
                their_common_partners=[],
            )
        
        games = len(matching_replays)
        wins = 0
        lead_counts: Counter[str] = Counter()
        lead_wins: Counter[str] = Counter()
        partner_counts: Counter[str] = Counter()
        
        for replay, perspective in matching_replays:
            # Determine win based on perspective
            if perspective == "p1":
                won = replay.winner == "p1"
                my_leads = replay.p1_leads or []
                opp_team = replay.p2_team or []
            else:
                won = replay.winner == "p2"
                my_leads = replay.p2_leads or []
                opp_team = replay.p1_team or []
            
            if won:
                wins += 1
            
            # Count my leads
            for lead in my_leads:
                lead_counts[lead] += 1
                if won:
                    lead_wins[lead] += 1
            
            # Count opponent's partners
            for p in opp_team:
                if isinstance(p, dict):
                    species = p.get("species", "")
                    if species.lower() != pokemon.lower():
                        partner_counts[species] += 1
        
        win_rate = (wins / games * 100) if games > 0 else 0.0
        
        my_leads = [
            LeadUsage(
                pokemon=p,
                count=count,
                win_rate=(lead_wins[p] / count * 100) if count > 0 else 0.0
            )
            for p, count in lead_counts.most_common(6)
        ]
        
        common_partners = [
            CommonPartner(pokemon=p, count=count)
            for p, count in partner_counts.most_common(5)
        ]
        
        return MatchupAnalysis(
            against=pokemon,
            games=games,
            win_rate=round(win_rate, 1),
            my_leads_when_facing=my_leads,
            their_common_partners=common_partners,
        )
