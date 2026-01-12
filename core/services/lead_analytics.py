"""
Lead Analytics Service - Analyzes lead pair performance for VGC doubles.

Provides:
- Lead pair win rates
- Lead usage rates
- Lead vs Lead matchup matrix
- Synergy scores
- Recommendations for lead selection
"""
from dataclasses import dataclass, field
from typing import Optional
from collections import defaultdict


# =============================================================================
# DATA MODELS
# =============================================================================

@dataclass
class LeadPairStats:
    """Statistics for a specific lead pair combination."""
    lead_a: str
    lead_b: str
    wins: int = 0
    total_games: int = 0
    
    @property
    def win_rate(self) -> float:
        return self.wins / self.total_games if self.total_games > 0 else 0.0
    
    @property
    def usage_rate(self) -> float:
        """Must be set externally based on total games in dataset."""
        return 0.0
    
    @property
    def leads_tuple(self) -> tuple[str, str]:
        """Sorted tuple for consistent comparison."""
        return tuple(sorted([self.lead_a, self.lead_b]))


@dataclass
class LeadMatchupStats:
    """Statistics for your leads vs opponent leads."""
    my_lead_a: str
    my_lead_b: str
    opp_lead_a: str
    opp_lead_b: str
    wins: int = 0
    total_games: int = 0
    
    @property
    def win_rate(self) -> float:
        return self.wins / self.total_games if self.total_games > 0 else 0.0
    
    @property
    def my_leads_tuple(self) -> tuple[str, str]:
        return tuple(sorted([self.my_lead_a, self.my_lead_b]))
    
    @property
    def opp_leads_tuple(self) -> tuple[str, str]:
        return tuple(sorted([self.opp_lead_a, self.opp_lead_b]))


@dataclass
class SingleLeadStats:
    """Statistics for a single Pokemon when used as lead."""
    pokemon: str
    wins: int = 0
    total_games: int = 0
    
    @property
    def win_rate(self) -> float:
        return self.wins / self.total_games if self.total_games > 0 else 0.0


@dataclass
class LeadSynergy:
    """Synergy score for a lead pair."""
    lead_a: str
    lead_b: str
    combined_win_rate: float
    individual_avg_win_rate: float
    synergy_score: float  # combined - individual_avg
    sample_size: int


@dataclass
class LeadRecommendation:
    """AI-powered lead recommendation."""
    context: str  # e.g., "When facing Flutter Mane"
    recommended_leads: tuple[str, str]
    win_rate: float
    sample_size: int
    reasoning: str


@dataclass
class LeadAnalyticsSummary:
    """Complete lead analytics summary."""
    best_lead_pairs: list[LeadPairStats]
    worst_lead_pairs: list[LeadPairStats]
    most_used_leads: list[LeadPairStats]
    underperforming_leads: list[SingleLeadStats]  # High usage, low win rate
    lead_matchups: list[LeadMatchupStats]
    synergy_scores: list[LeadSynergy]
    total_games_analyzed: int


# =============================================================================
# REPLAY DATA INTERFACE
# =============================================================================

@dataclass
class ReplayLeadData:
    """Simplified replay data for lead analytics."""
    replay_id: str
    my_leads: list[str]  # 2 Pokemon names
    opp_leads: list[str]  # 2 Pokemon names
    won: bool
    format: Optional[str] = None


# =============================================================================
# SERVICE CLASS
# =============================================================================

class LeadAnalyticsService:
    """
    Service for analyzing lead pair performance in VGC doubles.
    
    All methods are idempotent and side-effect free.
    """
    
    def __init__(self, min_sample_size: int = 3):
        """
        Initialize service.
        
        Args:
            min_sample_size: Minimum games required for stats to be included
        """
        self.min_sample_size = min_sample_size
    
    # -------------------------------------------------------------------------
    # CORE CALCULATIONS
    # -------------------------------------------------------------------------
    
    def calculate_lead_pair_stats(
        self,
        replays: list[ReplayLeadData],
    ) -> dict[tuple[str, str], LeadPairStats]:
        """
        Calculate win rate for each lead pair combination.
        
        Args:
            replays: List of replay data
            
        Returns:
            Dict mapping lead pair tuple to stats
        """
        stats: dict[tuple[str, str], LeadPairStats] = {}
        
        for replay in replays:
            if len(replay.my_leads) < 2:
                continue
            
            # Sort to create consistent key
            leads_key = tuple(sorted([replay.my_leads[0], replay.my_leads[1]]))
            
            if leads_key not in stats:
                stats[leads_key] = LeadPairStats(
                    lead_a=leads_key[0],
                    lead_b=leads_key[1],
                )
            
            stats[leads_key].total_games += 1
            if replay.won:
                stats[leads_key].wins += 1
        
        return stats
    
    def calculate_single_lead_stats(
        self,
        replays: list[ReplayLeadData],
    ) -> dict[str, SingleLeadStats]:
        """
        Calculate stats for each individual Pokemon when used as lead.
        
        Args:
            replays: List of replay data
            
        Returns:
            Dict mapping Pokemon name to stats
        """
        stats: dict[str, SingleLeadStats] = {}
        
        for replay in replays:
            for pokemon in replay.my_leads[:2]:
                if pokemon not in stats:
                    stats[pokemon] = SingleLeadStats(pokemon=pokemon)
                
                stats[pokemon].total_games += 1
                if replay.won:
                    stats[pokemon].wins += 1
        
        return stats
    
    def calculate_lead_matchups(
        self,
        replays: list[ReplayLeadData],
    ) -> dict[tuple, LeadMatchupStats]:
        """
        Calculate win rate for each lead vs lead combination.
        
        Args:
            replays: List of replay data
            
        Returns:
            Dict mapping (my_leads, opp_leads) to stats
        """
        stats: dict[tuple, LeadMatchupStats] = {}
        
        for replay in replays:
            if len(replay.my_leads) < 2 or len(replay.opp_leads) < 2:
                continue
            
            my_key = tuple(sorted([replay.my_leads[0], replay.my_leads[1]]))
            opp_key = tuple(sorted([replay.opp_leads[0], replay.opp_leads[1]]))
            matchup_key = (my_key, opp_key)
            
            if matchup_key not in stats:
                stats[matchup_key] = LeadMatchupStats(
                    my_lead_a=my_key[0],
                    my_lead_b=my_key[1],
                    opp_lead_a=opp_key[0],
                    opp_lead_b=opp_key[1],
                )
            
            stats[matchup_key].total_games += 1
            if replay.won:
                stats[matchup_key].wins += 1
        
        return stats
    
    def calculate_synergy_scores(
        self,
        replays: list[ReplayLeadData],
    ) -> list[LeadSynergy]:
        """
        Calculate synergy scores for lead pairs.
        
        Synergy = Combined Win Rate - Average Individual Win Rate
        Positive = Pair works better together than average
        Negative = Pair works worse together than average
        
        Args:
            replays: List of replay data
            
        Returns:
            List of synergy scores sorted by score descending
        """
        pair_stats = self.calculate_lead_pair_stats(replays)
        single_stats = self.calculate_single_lead_stats(replays)
        
        synergies = []
        
        for leads_key, pair_stat in pair_stats.items():
            if pair_stat.total_games < self.min_sample_size:
                continue
            
            lead_a, lead_b = leads_key
            
            # Get individual win rates
            wr_a = single_stats.get(lead_a, SingleLeadStats(lead_a)).win_rate
            wr_b = single_stats.get(lead_b, SingleLeadStats(lead_b)).win_rate
            
            individual_avg = (wr_a + wr_b) / 2
            combined_wr = pair_stat.win_rate
            synergy_score = combined_wr - individual_avg
            
            synergies.append(LeadSynergy(
                lead_a=lead_a,
                lead_b=lead_b,
                combined_win_rate=combined_wr,
                individual_avg_win_rate=individual_avg,
                synergy_score=synergy_score,
                sample_size=pair_stat.total_games,
            ))
        
        # Sort by synergy score descending
        synergies.sort(key=lambda x: x.synergy_score, reverse=True)
        
        return synergies
    
    def calculate_conditional_leads(
        self,
        replays: list[ReplayLeadData],
        opponent_contains: str,
    ) -> list[LeadPairStats]:
        """
        Calculate best leads when opponent team/leads contain a specific Pokemon.
        
        Args:
            replays: List of replay data
            opponent_contains: Pokemon name to filter opponent leads by (case-insensitive)
            
        Returns:
            Lead pair stats sorted by win rate descending
        """
        # Case-insensitive matching
        opponent_lower = opponent_contains.lower()
        
        # Filter replays where opponent leads contain the Pokemon
        filtered = [
            r for r in replays 
            if any(lead.lower() == opponent_lower for lead in r.opp_leads[:2])
        ]
        
        if not filtered:
            return []
        
        pair_stats = self.calculate_lead_pair_stats(filtered)
        
        # Convert to list and sort by win rate
        result = [
            s for s in pair_stats.values() 
            if s.total_games >= self.min_sample_size
        ]
        result.sort(key=lambda x: x.win_rate, reverse=True)
        
        return result
    
    # -------------------------------------------------------------------------
    # DELIVERABLE FUNCTIONS
    # -------------------------------------------------------------------------
    
    def get_best_lead_pairs(
        self,
        replays: list[ReplayLeadData],
        limit: int = 5,
    ) -> list[LeadPairStats]:
        """
        Get top performing lead pairs by win rate.
        
        Args:
            replays: List of replay data
            limit: Maximum results to return
            
        Returns:
            Top N lead pairs by win rate
        """
        pair_stats = self.calculate_lead_pair_stats(replays)
        
        result = [
            s for s in pair_stats.values() 
            if s.total_games >= self.min_sample_size
        ]
        result.sort(key=lambda x: x.win_rate, reverse=True)
        
        return result[:limit]
    
    def get_worst_lead_pairs(
        self,
        replays: list[ReplayLeadData],
        limit: int = 5,
    ) -> list[LeadPairStats]:
        """
        Get worst performing lead pairs by win rate.
        
        Args:
            replays: List of replay data
            limit: Maximum results to return
            
        Returns:
            Bottom N lead pairs by win rate
        """
        pair_stats = self.calculate_lead_pair_stats(replays)
        
        result = [
            s for s in pair_stats.values() 
            if s.total_games >= self.min_sample_size
        ]
        result.sort(key=lambda x: x.win_rate)
        
        return result[:limit]
    
    def get_most_used_leads(
        self,
        replays: list[ReplayLeadData],
        limit: int = 5,
    ) -> list[LeadPairStats]:
        """
        Get most frequently used lead pairs.
        
        Args:
            replays: List of replay data
            limit: Maximum results to return
            
        Returns:
            Top N lead pairs by usage
        """
        pair_stats = self.calculate_lead_pair_stats(replays)
        
        result = list(pair_stats.values())
        result.sort(key=lambda x: x.total_games, reverse=True)
        
        return result[:limit]
    
    def get_underperforming_leads(
        self,
        replays: list[ReplayLeadData],
        usage_threshold: float = 0.2,
        limit: int = 5,
    ) -> list[SingleLeadStats]:
        """
        Get Pokemon that are frequently led but underperform.
        
        High usage + low win rate = problem lead
        
        Args:
            replays: List of replay data
            usage_threshold: Minimum usage rate to consider (0.0 to 1.0)
            limit: Maximum results to return
            
        Returns:
            Pokemon with high usage but low win rate
        """
        single_stats = self.calculate_single_lead_stats(replays)
        total_games = len(replays)
        
        if total_games == 0:
            return []
        
        # Filter by usage threshold and minimum sample
        candidates = []
        for pokemon, stats in single_stats.items():
            usage_rate = stats.total_games / total_games
            if usage_rate >= usage_threshold and stats.total_games >= self.min_sample_size:
                candidates.append(stats)
        
        # Sort by win rate ascending (worst first)
        candidates.sort(key=lambda x: x.win_rate)
        
        return candidates[:limit]
    
    def get_problematic_matchups(
        self,
        replays: list[ReplayLeadData],
        limit: int = 5,
    ) -> list[LeadMatchupStats]:
        """
        Get lead matchups where you consistently lose.
        
        Args:
            replays: List of replay data
            limit: Maximum results to return
            
        Returns:
            Worst lead-vs-lead matchups by win rate
        """
        matchup_stats = self.calculate_lead_matchups(replays)
        
        result = [
            s for s in matchup_stats.values() 
            if s.total_games >= self.min_sample_size
        ]
        result.sort(key=lambda x: x.win_rate)
        
        return result[:limit]
    
    def get_winning_matchups(
        self,
        replays: list[ReplayLeadData],
        limit: int = 5,
    ) -> list[LeadMatchupStats]:
        """
        Get lead matchups where you consistently win.
        
        Args:
            replays: List of replay data
            limit: Maximum results to return
            
        Returns:
            Best lead-vs-lead matchups by win rate
        """
        matchup_stats = self.calculate_lead_matchups(replays)
        
        result = [
            s for s in matchup_stats.values() 
            if s.total_games >= self.min_sample_size
        ]
        result.sort(key=lambda x: x.win_rate, reverse=True)
        
        return result[:limit]
    
    def get_full_summary(
        self,
        replays: list[ReplayLeadData],
    ) -> LeadAnalyticsSummary:
        """
        Get complete lead analytics summary.
        
        Args:
            replays: List of replay data
            
        Returns:
            Full analytics summary with all metrics
        """
        return LeadAnalyticsSummary(
            best_lead_pairs=self.get_best_lead_pairs(replays),
            worst_lead_pairs=self.get_worst_lead_pairs(replays),
            most_used_leads=self.get_most_used_leads(replays),
            underperforming_leads=self.get_underperforming_leads(replays),
            lead_matchups=self.get_problematic_matchups(replays, limit=10),
            synergy_scores=self.calculate_synergy_scores(replays)[:10],
            total_games_analyzed=len(replays),
        )
    
    def get_lead_recommendation(
        self,
        replays: list[ReplayLeadData],
        opponent_pokemon: str,
    ) -> LeadRecommendation | None:
        """
        Get AI-style lead recommendation when facing specific Pokemon.
        
        Args:
            replays: List of replay data
            opponent_pokemon: Pokemon the opponent has
            
        Returns:
            Lead recommendation or None if insufficient data
        """
        best_leads = self.calculate_conditional_leads(replays, opponent_pokemon)
        
        if not best_leads:
            return None
        
        best = best_leads[0]
        
        return LeadRecommendation(
            context=f"When facing {opponent_pokemon}",
            recommended_leads=(best.lead_a, best.lead_b),
            win_rate=best.win_rate,
            sample_size=best.total_games,
            reasoning=f"This lead pair has {best.win_rate:.0%} win rate over {best.total_games} games against teams with {opponent_pokemon}",
        )
