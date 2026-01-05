"""Analytics request/response schemas."""
from pydantic import BaseModel


class LeadUsage(BaseModel):
    """Lead Pokémon usage statistics."""
    pokemon: str
    count: int
    win_rate: float


class TeraUsage(BaseModel):
    """Tera type usage statistics."""
    pokemon: str
    type: str
    count: int


class OpponentLead(BaseModel):
    """Opponent lead Pokémon seen."""
    pokemon: str
    count: int


class AnalyticsSummary(BaseModel):
    """Aggregate analytics summary for a user."""
    total_replays: int
    win_rate: float
    wins: int
    losses: int
    avg_turns: float
    
    most_used_leads: list[LeadUsage]
    opponent_leads_seen: list[OpponentLead]
    tera_usage: list[TeraUsage]


class CommonPartner(BaseModel):
    """Common teammate for a specific Pokémon."""
    pokemon: str
    count: int


class MatchupAnalysis(BaseModel):
    """Analysis of performance against specific Pokémon."""
    against: str
    games: int
    win_rate: float
    
    my_leads_when_facing: list[LeadUsage]
    their_common_partners: list[CommonPartner]
