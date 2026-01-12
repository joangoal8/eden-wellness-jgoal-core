"""
Unit tests for Lead Analytics Service.
"""
import pytest
from core.services.lead_analytics import (
    LeadAnalyticsService,
    ReplayLeadData,
    LeadPairStats,
)


# =============================================================================
# FIXTURES
# =============================================================================

@pytest.fixture
def service():
    return LeadAnalyticsService(min_sample_size=2)


@pytest.fixture
def sample_replays():
    """Sample replay data with varied lead combinations."""
    return [
        # Incineroar + Rillaboom vs Flutter Mane + Chien-Pao - wins
        ReplayLeadData("r1", ["Incineroar", "Rillaboom"], ["Flutter Mane", "Chien-Pao"], True),
        ReplayLeadData("r2", ["Incineroar", "Rillaboom"], ["Flutter Mane", "Urshifu"], True),
        ReplayLeadData("r3", ["Incineroar", "Rillaboom"], ["Raging Bolt", "Farigiraf"], True),
        ReplayLeadData("r4", ["Incineroar", "Rillaboom"], ["Flutter Mane", "Chien-Pao"], False),
        
        # Urshifu + Flutter Mane - poor performance
        ReplayLeadData("r5", ["Urshifu", "Flutter Mane"], ["Incineroar", "Farigiraf"], False),
        ReplayLeadData("r6", ["Urshifu", "Flutter Mane"], ["Incineroar", "Rillaboom"], False),
        ReplayLeadData("r7", ["Urshifu", "Flutter Mane"], ["Raging Bolt", "Amoonguss"], False),
        
        # Farigiraf + Torkoal - good performance
        ReplayLeadData("r8", ["Farigiraf", "Torkoal"], ["Incineroar", "Urshifu"], True),
        ReplayLeadData("r9", ["Farigiraf", "Torkoal"], ["Rillaboom", "Chien-Pao"], True),
        ReplayLeadData("r10", ["Farigiraf", "Torkoal"], ["Flutter Mane", "Urshifu"], True),
    ]


# =============================================================================
# LEAD PAIR STATS TESTS
# =============================================================================

class TestLeadPairStats:
    def test_calculate_lead_pair_stats(self, service, sample_replays):
        """Test basic lead pair stats calculation."""
        stats = service.calculate_lead_pair_stats(sample_replays)
        
        # Check Incineroar + Rillaboom: 3 wins / 4 games = 75%
        inci_rilla_key = tuple(sorted(["Incineroar", "Rillaboom"]))
        assert inci_rilla_key in stats
        assert stats[inci_rilla_key].wins == 3
        assert stats[inci_rilla_key].total_games == 4
        assert stats[inci_rilla_key].win_rate == 0.75
    
    def test_best_lead_pairs(self, service, sample_replays):
        """Test getting best lead pairs."""
        best = service.get_best_lead_pairs(sample_replays, limit=3)
        
        # Farigiraf + Torkoal should be best (100% win rate)
        assert len(best) > 0
        assert best[0].win_rate == 1.0
    
    def test_worst_lead_pairs(self, service, sample_replays):
        """Test getting worst lead pairs."""
        worst = service.get_worst_lead_pairs(sample_replays, limit=3)
        
        # Urshifu + Flutter Mane should be worst (0% win rate)
        assert len(worst) > 0
        assert worst[0].win_rate == 0.0


# =============================================================================
# SINGLE LEAD STATS TESTS
# =============================================================================

class TestSingleLeadStats:
    def test_calculate_single_lead_stats(self, service, sample_replays):
        """Test individual Pokemon lead stats."""
        stats = service.calculate_single_lead_stats(sample_replays)
        
        # Incineroar appears in 4 games
        assert "Incineroar" in stats
        assert stats["Incineroar"].total_games == 4
    
    def test_underperforming_leads(self, service, sample_replays):
        """Test finding underperforming leads."""
        underperforming = service.get_underperforming_leads(
            sample_replays, 
            usage_threshold=0.1,  # Low threshold for test
            limit=5
        )
        
        # Flutter Mane and Urshifu should appear (0% in poor combo)
        pokemon_names = [p.pokemon for p in underperforming]
        assert any(p.win_rate < 0.5 for p in underperforming)


# =============================================================================
# LEAD MATCHUP TESTS
# =============================================================================

class TestLeadMatchups:
    def test_calculate_lead_matchups(self, service, sample_replays):
        """Test lead vs lead matchup calculation."""
        matchups = service.calculate_lead_matchups(sample_replays)
        
        assert len(matchups) > 0
    
    def test_problematic_matchups(self, service, sample_replays):
        """Test getting problematic matchups."""
        problems = service.get_problematic_matchups(sample_replays, limit=5)
        
        # Should find matchups with low win rates
        assert len(problems) > 0
        if problems:
            assert problems[0].win_rate <= 0.5


# =============================================================================
# SYNERGY TESTS
# =============================================================================

class TestSynergyScores:
    def test_calculate_synergy(self, service, sample_replays):
        """Test synergy score calculation."""
        synergies = service.calculate_synergy_scores(sample_replays)
        
        # Should have synergy scores for pairs with enough games
        assert len(synergies) > 0
        
        # First should have positive synergy (if sorted desc)
        if synergies:
            best_synergy = synergies[0]
            # Synergy score can be positive or negative
            assert isinstance(best_synergy.synergy_score, float)


# =============================================================================
# RECOMMENDATION TESTS
# =============================================================================

class TestRecommendations:
    def test_lead_recommendation(self, service, sample_replays):
        """Test lead recommendation against specific Pokemon."""
        recommendation = service.get_lead_recommendation(sample_replays, "Flutter Mane")
        
        # Should get a recommendation when FL is in opponent leads
        assert recommendation is not None
        assert recommendation.context == "When facing Flutter Mane"
        assert len(recommendation.recommended_leads) == 2
    
    def test_recommendation_no_data(self, service, sample_replays):
        """Test recommendation when no matching data."""
        recommendation = service.get_lead_recommendation(sample_replays, "Pikachu")
        
        # No games against Pikachu
        assert recommendation is None


# =============================================================================
# SUMMARY TESTS
# =============================================================================

class TestFullSummary:
    def test_full_summary(self, service, sample_replays):
        """Test complete summary generation."""
        summary = service.get_full_summary(sample_replays)
        
        assert summary.total_games_analyzed == len(sample_replays)
        assert len(summary.best_lead_pairs) > 0
        assert len(summary.worst_lead_pairs) > 0
        assert len(summary.most_used_leads) > 0


# =============================================================================
# EDGE CASES
# =============================================================================

class TestEdgeCases:
    def test_empty_replays(self, service):
        """Test with empty replay list."""
        assert service.get_best_lead_pairs([]) == []
        assert service.get_worst_lead_pairs([]) == []
        assert service.get_full_summary([]).total_games_analyzed == 0
    
    def test_single_replay(self, service):
        """Test with single replay (below min_sample_size)."""
        single = [ReplayLeadData("r1", ["A", "B"], ["X", "Y"], True)]
        
        # Should return empty due to min_sample_size=2
        assert service.get_best_lead_pairs(single) == []
