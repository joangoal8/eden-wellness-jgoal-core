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
        
        # Determine wins/losses based on user's showdown username
        # For now, count p1 wins as wins (assume user imports their perspective)
        wins = sum(1 for r in replays if r.winner == "p1")
        losses = total - wins
        win_rate = (wins / total * 100) if total > 0 else 0.0
        
        avg_turns = sum(r.turns for r in replays) / total if total > 0 else 0.0
        
        # Calculate lead usage
        lead_counts: Counter[str] = Counter()
        lead_wins: Counter[str] = Counter()
        for replay in replays:
            for lead in replay.p1_leads:
                lead_counts[lead] += 1
                if replay.winner == "p1":
                    lead_wins[lead] += 1
        
        most_used_leads = [
            LeadUsage(
                pokemon=pokemon,
                count=count,
                win_rate=(lead_wins[pokemon] / count * 100) if count > 0 else 0.0
            )
            for pokemon, count in lead_counts.most_common(10)
        ]
        
        # Calculate opponent leads seen
        opponent_lead_counts: Counter[str] = Counter()
        for replay in replays:
            for lead in replay.p2_leads:
                opponent_lead_counts[lead] += 1
        
        opponent_leads_seen = [
            OpponentLead(pokemon=pokemon, count=count)
            for pokemon, count in opponent_lead_counts.most_common(10)
        ]
        
        # Calculate Tera usage (from p1 team analytics)
        tera_counts: Counter[tuple[str, str]] = Counter()
        for replay in replays:
            for pokemon in replay.p1_team:
                if isinstance(pokemon, dict) and pokemon.get("tera_type"):
                    tera_counts[(pokemon["species"], pokemon["tera_type"])] += 1
        
        tera_usage = [
            TeraUsage(pokemon=pokemon, type=tera_type, count=count)
            for (pokemon, tera_type), count in tera_counts.most_common(10)
        ]
        
        return AnalyticsSummary(
            total_replays=total,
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
        # Find replays where opponent had this Pokemon
        query = select(Replay).where(
            Replay.user_id == user_id,
        )
        result = await self.session.execute(query)
        replays = result.scalars().all()
        
        # Filter to replays where p2 had this Pokemon
        matching_replays = [
            r for r in replays
            if any(
                isinstance(p, dict) and p.get("species", "").lower() == pokemon.lower()
                for p in r.p2_team
            )
        ]
        
        if not matching_replays:
            return MatchupAnalysis(
                against=pokemon,
                games=0,
                win_rate=0.0,
                my_leads_when_facing=[],
                their_common_partners=[],
            )
        
        games = len(matching_replays)
        wins = sum(1 for r in matching_replays if r.winner == "p1")
        win_rate = (wins / games * 100) if games > 0 else 0.0
        
        # Leads used when facing this Pokemon
        lead_counts: Counter[str] = Counter()
        lead_wins: Counter[str] = Counter()
        for replay in matching_replays:
            for lead in replay.p1_leads:
                lead_counts[lead] += 1
                if replay.winner == "p1":
                    lead_wins[lead] += 1
        
        my_leads = [
            LeadUsage(
                pokemon=p,
                count=count,
                win_rate=(lead_wins[p] / count * 100) if count > 0 else 0.0
            )
            for p, count in lead_counts.most_common(6)
        ]
        
        # Common partners of this Pokemon on opponent teams
        partner_counts: Counter[str] = Counter()
        for replay in matching_replays:
            for p in replay.p2_team:
                if isinstance(p, dict):
                    species = p.get("species", "")
                    if species.lower() != pokemon.lower():
                        partner_counts[species] += 1
        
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
