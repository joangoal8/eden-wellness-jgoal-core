"""
Matchup Statistics Service - Computes win rates and attendance metrics.

Provides:
- Win rate calculations per entity
- Attendance rate calculations
- Ranked matchup summaries (best/worst)
"""
from dataclasses import dataclass
from typing import Literal


# =============================================================================
# DATA MODELS
# =============================================================================

@dataclass
class GameEvent:
    """Raw game event data for a single match."""
    entity_name: str  # Primary entity (e.g., 'Incineroar')
    opponent_name: str  # Opponent's name
    win_flag: bool  # True if entity won
    played_flag: bool  # True if match was fully recorded
    event_id: str  # Unique match identifier


@dataclass
class MatchupStats:
    """Aggregated statistics for a single entity."""
    entity_name: str
    wins: int
    total_games: int
    win_rate: float  # 0.0 to 1.0
    attendance_rate: float  # 0.0 to 1.0


# =============================================================================
# SERVICE CLASS
# =============================================================================

class MatchupStatsService:
    """
    Service for calculating matchup statistics from game event data.
    
    All methods are idempotent and side-effect free.
    """
    
    def calculate_win_rate(
        self,
        entity_name: str,
        game_data: list[GameEvent],
    ) -> float:
        """
        Calculate win rate for a specific entity.
        
        Win Rate = Total Games Won / Total Games Played
        
        Args:
            entity_name: The entity to calculate win rate for
            game_data: List of game events
            
        Returns:
            Win rate as float between 0.0 and 1.0
        """
        if not game_data:
            return 0.0
        
        entity_games = [g for g in game_data if g.entity_name == entity_name]
        
        if not entity_games:
            return 0.0
        
        total_played = len(entity_games)
        total_wins = sum(1 for g in entity_games if g.win_flag)
        
        return total_wins / total_played if total_played > 0 else 0.0
    
    def calculate_attendance_rate(
        self,
        entity_name: str,
        game_data: list[GameEvent],
    ) -> float:
        """
        Calculate attendance rate for a specific entity.
        
        Attendance Rate = Total Games Recorded / Total Games Played
        
        Args:
            entity_name: The entity to calculate attendance for
            game_data: List of game events
            
        Returns:
            Attendance rate as float between 0.0 and 1.0
        """
        if not game_data:
            return 0.0
        
        entity_games = [g for g in game_data if g.entity_name == entity_name]
        
        if not entity_games:
            return 0.0
        
        total_games = len(entity_games)
        total_recorded = sum(1 for g in entity_games if g.played_flag)
        
        return total_recorded / total_games if total_games > 0 else 0.0
    
    def get_detailed_stats(
        self,
        entity_name: str,
        game_data: list[GameEvent],
    ) -> MatchupStats:
        """
        Calculate complete statistics for a single entity.
        
        Args:
            entity_name: The entity to get stats for
            game_data: List of game events
            
        Returns:
            MatchupStats object with all calculated metrics
        """
        entity_games = [g for g in game_data if g.entity_name == entity_name]
        
        total_games = len(entity_games)
        wins = sum(1 for g in entity_games if g.win_flag)
        recorded = sum(1 for g in entity_games if g.played_flag)
        
        win_rate = wins / total_games if total_games > 0 else 0.0
        attendance_rate = recorded / total_games if total_games > 0 else 0.0
        
        return MatchupStats(
            entity_name=entity_name,
            wins=wins,
            total_games=total_games,
            win_rate=win_rate,
            attendance_rate=attendance_rate,
        )
    
    def get_summary_ranking(
        self,
        game_data: list[GameEvent],
        sort_field: Literal["win_rate", "attendance_rate"] = "win_rate",
        sort_order: Literal["asc", "desc"] = "desc",
    ) -> list[MatchupStats]:
        """
        Calculate stats for all entities and rank them.
        
        Args:
            game_data: List of game events
            sort_field: Field to sort by ("win_rate" or "attendance_rate")
            sort_order: Sort direction ("asc" or "desc")
            
        Returns:
            Sorted list of MatchupStats for all unique entities
        """
        if not game_data:
            return []
        
        # Get unique entity names
        unique_entities = set(g.entity_name for g in game_data)
        
        # Calculate stats for each entity
        stats_list = [
            self.get_detailed_stats(entity, game_data)
            for entity in unique_entities
        ]
        
        # Sort by specified field
        reverse = sort_order == "desc"
        
        if sort_field == "win_rate":
            stats_list.sort(key=lambda s: s.win_rate, reverse=reverse)
        elif sort_field == "attendance_rate":
            stats_list.sort(key=lambda s: s.attendance_rate, reverse=reverse)
        
        return stats_list
    
    # -------------------------------------------------------------------------
    # DELIVERABLE FUNCTIONS
    # -------------------------------------------------------------------------
    
    def get_best_matchups(
        self,
        game_data: list[GameEvent],
        limit: int = 5,
    ) -> list[MatchupStats]:
        """
        Get top entities by win rate (highest win rates).
        
        Args:
            game_data: List of game events
            limit: Maximum number of results (default 5)
            
        Returns:
            Top N entities ranked by win rate descending
        """
        ranking = self.get_summary_ranking(
            game_data,
            sort_field="win_rate",
            sort_order="desc",
        )
        return ranking[:limit]
    
    def get_worst_matchups(
        self,
        game_data: list[GameEvent],
        limit: int = 5,
    ) -> list[MatchupStats]:
        """
        Get bottom entities by win rate (lowest win rates).
        
        Args:
            game_data: List of game events
            limit: Maximum number of results (default 5)
            
        Returns:
            Bottom N entities ranked by win rate ascending
        """
        ranking = self.get_summary_ranking(
            game_data,
            sort_field="win_rate",
            sort_order="asc",
        )
        return ranking[:limit]
    
    def get_highest_attendance(
        self,
        game_data: list[GameEvent],
        limit: int = 5,
    ) -> list[MatchupStats]:
        """
        Get top entities by attendance rate (most recorded matches).
        
        Args:
            game_data: List of game events
            limit: Maximum number of results (default 5)
            
        Returns:
            Top N entities ranked by attendance rate descending
        """
        ranking = self.get_summary_ranking(
            game_data,
            sort_field="attendance_rate",
            sort_order="desc",
        )
        return ranking[:limit]
    
    def get_lowest_attendance(
        self,
        game_data: list[GameEvent],
        limit: int = 5,
    ) -> list[MatchupStats]:
        """
        Get bottom entities by attendance rate (least recorded matches).
        
        Args:
            game_data: List of game events
            limit: Maximum number of results (default 5)
            
        Returns:
            Bottom N entities ranked by attendance rate ascending
        """
        ranking = self.get_summary_ranking(
            game_data,
            sort_field="attendance_rate",
            sort_order="asc",
        )
        return ranking[:limit]
