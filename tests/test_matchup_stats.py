"""
Unit tests for Matchup Statistics Service.
"""
import pytest
from core.services.matchup_stats import GameEvent, MatchupStats, MatchupStatsService


# =============================================================================
# FIXTURES
# =============================================================================

@pytest.fixture
def service():
    return MatchupStatsService()


@pytest.fixture
def sample_game_data():
    """Sample game data with various outcomes."""
    return [
        GameEvent("Incineroar", "Rillaboom", True, True, "game_001"),
        GameEvent("Incineroar", "Flutter Mane", True, True, "game_002"),
        GameEvent("Incineroar", "Urshifu", False, True, "game_003"),
        GameEvent("Incineroar", "Raging Bolt", True, True, "game_004"),
        GameEvent("Rillaboom", "Incineroar", False, True, "game_005"),
        GameEvent("Rillaboom", "Flutter Mane", True, True, "game_006"),
        GameEvent("Rillaboom", "Urshifu", False, False, "game_007"),  # Not recorded
        GameEvent("Flutter Mane", "Incineroar", False, True, "game_008"),
        GameEvent("Flutter Mane", "Rillaboom", False, True, "game_009"),
        GameEvent("Urshifu", "Incineroar", True, True, "game_010"),
    ]


# =============================================================================
# WIN RATE TESTS
# =============================================================================

class TestCalculateWinRate:
    def test_win_rate_calculation(self, service, sample_game_data):
        """Test basic win rate calculation."""
        # Incineroar: 3 wins out of 4 games = 0.75
        rate = service.calculate_win_rate("Incineroar", sample_game_data)
        assert rate == 0.75
    
    def test_win_rate_zero_wins(self, service, sample_game_data):
        """Test win rate with zero wins."""
        # Flutter Mane: 0 wins out of 2 games = 0.0
        rate = service.calculate_win_rate("Flutter Mane", sample_game_data)
        assert rate == 0.0
    
    def test_win_rate_all_wins(self, service, sample_game_data):
        """Test win rate with all wins."""
        # Urshifu: 1 win out of 1 game = 1.0
        rate = service.calculate_win_rate("Urshifu", sample_game_data)
        assert rate == 1.0
    
    def test_win_rate_empty_data(self, service):
        """Test win rate with empty game data."""
        rate = service.calculate_win_rate("Anything", [])
        assert rate == 0.0
    
    def test_win_rate_entity_not_found(self, service, sample_game_data):
        """Test win rate for entity not in data."""
        rate = service.calculate_win_rate("Pikachu", sample_game_data)
        assert rate == 0.0


# =============================================================================
# ATTENDANCE RATE TESTS
# =============================================================================

class TestCalculateAttendanceRate:
    def test_attendance_all_recorded(self, service, sample_game_data):
        """Test attendance when all games are recorded."""
        # Incineroar: 4 recorded out of 4 = 1.0
        rate = service.calculate_attendance_rate("Incineroar", sample_game_data)
        assert rate == 1.0
    
    def test_attendance_partial_recorded(self, service, sample_game_data):
        """Test attendance with partial recording."""
        # Rillaboom: 2 recorded out of 3 games = 0.666...
        rate = service.calculate_attendance_rate("Rillaboom", sample_game_data)
        assert abs(rate - 0.6666666666666666) < 0.0001
    
    def test_attendance_empty_data(self, service):
        """Test attendance with empty game data."""
        rate = service.calculate_attendance_rate("Anything", [])
        assert rate == 0.0


# =============================================================================
# DETAILED STATS TESTS
# =============================================================================

class TestGetDetailedStats:
    def test_detailed_stats(self, service, sample_game_data):
        """Test detailed stats calculation."""
        stats = service.get_detailed_stats("Incineroar", sample_game_data)
        
        assert stats.entity_name == "Incineroar"
        assert stats.wins == 3
        assert stats.total_games == 4
        assert stats.win_rate == 0.75
        assert stats.attendance_rate == 1.0
    
    def test_detailed_stats_not_found(self, service, sample_game_data):
        """Test detailed stats for entity not in data."""
        stats = service.get_detailed_stats("Pikachu", sample_game_data)
        
        assert stats.entity_name == "Pikachu"
        assert stats.wins == 0
        assert stats.total_games == 0
        assert stats.win_rate == 0.0
        assert stats.attendance_rate == 0.0


# =============================================================================
# RANKING TESTS
# =============================================================================

class TestGetSummaryRanking:
    def test_ranking_by_win_rate_desc(self, service, sample_game_data):
        """Test ranking by win rate descending."""
        ranking = service.get_summary_ranking(
            sample_game_data,
            sort_field="win_rate",
            sort_order="desc"
        )
        
        # Urshifu (1.0), Incineroar (0.75), Rillaboom (0.333), Flutter Mane (0.0)
        assert len(ranking) == 4
        assert ranking[0].entity_name == "Urshifu"
        assert ranking[0].win_rate == 1.0
        assert ranking[-1].entity_name == "Flutter Mane"
        assert ranking[-1].win_rate == 0.0
    
    def test_ranking_by_win_rate_asc(self, service, sample_game_data):
        """Test ranking by win rate ascending."""
        ranking = service.get_summary_ranking(
            sample_game_data,
            sort_field="win_rate",
            sort_order="asc"
        )
        
        assert ranking[0].entity_name == "Flutter Mane"
        assert ranking[0].win_rate == 0.0
    
    def test_ranking_empty_data(self, service):
        """Test ranking with empty data."""
        ranking = service.get_summary_ranking([])
        assert ranking == []


# =============================================================================
# DELIVERABLE FUNCTION TESTS
# =============================================================================

class TestBestMatchups:
    def test_best_matchups(self, service, sample_game_data):
        """Test getting best matchups."""
        best = service.get_best_matchups(sample_game_data)
        
        assert len(best) <= 5
        assert best[0].entity_name == "Urshifu"
        assert best[0].win_rate == 1.0
    
    def test_best_matchups_limit(self, service, sample_game_data):
        """Test best matchups with custom limit."""
        best = service.get_best_matchups(sample_game_data, limit=2)
        assert len(best) == 2


class TestWorstMatchups:
    def test_worst_matchups(self, service, sample_game_data):
        """Test getting worst matchups."""
        worst = service.get_worst_matchups(sample_game_data)
        
        assert len(worst) <= 5
        assert worst[0].entity_name == "Flutter Mane"
        assert worst[0].win_rate == 0.0


class TestHighestAttendance:
    def test_highest_attendance(self, service, sample_game_data):
        """Test getting highest attendance."""
        highest = service.get_highest_attendance(sample_game_data)
        
        assert len(highest) <= 5
        # Multiple entities have 1.0 attendance, just verify it's sorted desc
        assert highest[0].attendance_rate >= highest[-1].attendance_rate


class TestLowestAttendance:
    def test_lowest_attendance(self, service, sample_game_data):
        """Test getting lowest attendance."""
        lowest = service.get_lowest_attendance(sample_game_data)
        
        assert len(lowest) <= 5
        # Rillaboom has lowest attendance (0.666...)
        assert lowest[0].entity_name == "Rillaboom"
