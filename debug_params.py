import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))

from core.database import get_async_session_maker
from core.services.benchmark_service import BenchmarkService

async def debug_sync():
    print("Starting debug...")
    session_maker = get_async_session_maker()
    async with session_maker() as session:
        service = BenchmarkService(session)
        
        # 1. Check get_teams_with_slots
        print("Fetching teams...")
        teams = await service.get_teams_with_slots(
            regulation="F", 
            limit=5, 
            offset=0, 
            parsed_only=False
        )
        print(f"Fetched {len(teams)} teams")
        
        unparsed = [t for t in teams if not t.is_parsed and t.pokepaste_url]
        print(f"Unparsed with URL: {len(unparsed)}")
        
        if unparsed:
            team = unparsed[0]
            print(f"Attempting to parse team: {team.id}")
            print(f"URL: {team.pokepaste_url}")
            try:
                slots_count = await service.parse_and_create_slots(team)
                print(f"Success! Created {slots_count} slots")
            except Exception as e:
                print(f"Error parsing: {e}")
                import traceback
                traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(debug_sync())
