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


# =============================================================================
# LEAD ANALYTICS SCHEMAS
# =============================================================================

class LeadPairResponse(BaseModel):
    """Lead pair statistics response."""
    lead_a: str
    lead_b: str
    wins: int
    total_games: int
    win_rate: float


class LeadMatchupResponse(BaseModel):
    """Lead vs lead matchup response."""
    my_leads: list[str]
    opponent_leads: list[str]
    wins: int
    total_games: int
    win_rate: float


class SingleLeadResponse(BaseModel):
    """Single Pokemon lead statistics."""
    pokemon: str
    wins: int
    total_games: int
    win_rate: float


class LeadSynergyResponse(BaseModel):
    """Lead synergy score response."""
    lead_a: str
    lead_b: str
    combined_win_rate: float
    individual_avg_win_rate: float
    synergy_score: float
    sample_size: int


class LeadRecommendationResponse(BaseModel):
    """AI lead recommendation response."""
    context: str
    recommended_leads: list[str]
    win_rate: float
    sample_size: int
    reasoning: str


class LeadAnalyticsSummaryResponse(BaseModel):
    """Complete lead analytics summary."""
    best_lead_pairs: list[LeadPairResponse]
    worst_lead_pairs: list[LeadPairResponse]
    most_used_leads: list[LeadPairResponse]
    underperforming_leads: list[SingleLeadResponse]
    problematic_matchups: list[LeadMatchupResponse]
    synergy_scores: list[LeadSynergyResponse]
    total_games_analyzed: int

