#!/usr/bin/env python3
"""
Benchmark Teams Sync Script - Internal backoffice tool.

Syncs competitive VGC teams from VGCPastes and parses their Pokepastes
to populate benchmark_team_slots with proper Pokedex references.

Usage:
    python scripts/sync_benchmark_teams.py --regulation I --months-back 3
    python scripts/sync_benchmark_teams.py --regulation I --parse-only
    python scripts/sync_benchmark_teams.py --all --months-back 6
"""
import asyncio
import argparse
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from core.config import get_settings
from core.services.benchmark_service import BenchmarkService


settings = get_settings()

# Supported regulations
REGULATIONS = ["I", "H", "G", "F"]


async def get_session():
    """Create async database session."""
    # Convert sync URL to async
    db_url = settings.database_url
    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+asyncpg://")
    
    engine = create_async_engine(db_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    async with async_session() as session:
        yield session


async def sync_regulation(regulation: str, months_back: int, parse_slots: bool = True):
    """Sync teams for a single regulation."""
    print(f"\n{'='*60}")
    print(f"Syncing Regulation {regulation}")
    print(f"{'='*60}")
    
    async for session in get_session():
        service = BenchmarkService(session)
        
        # Step 1: Sync from Google Sheets
        print(f"\n[1/2] Fetching teams from VGCPastes (last {months_back} months)...")
        try:
            result = await service.sync_regulation(regulation, months_back=months_back)
            print(f"  ✓ Created: {result['created']}")
            print(f"  ✓ Updated: {result['updated']}")
            print(f"  ✓ Skipped: {result['skipped']}")
            print(f"  Total: {result['total']}")
        except ValueError as e:
            print(f"  ✗ Error: {e}")
            return
        
        if not parse_slots:
            print("\n[2/2] Skipping slot parsing (--no-parse)")
            return
        
        # Step 2: Parse Pokepastes to create slots
        print(f"\n[2/2] Parsing Pokepastes to create slots...")
        
        # Get all unparsed teams
        teams = await service.get_teams_with_slots(
            regulation, limit=500, offset=0, parsed_only=False
        )
        
        unparsed = [t for t in teams if not t.is_parsed and t.pokepaste_url]
        print(f"  Found {len(unparsed)} unparsed teams with Pokepaste URLs")
        
        parsed_count = 0
        total_slots = 0
        errors = 0
        
        for i, team in enumerate(unparsed, 1):
            try:
                slots = await service.parse_and_create_slots(team)
                parsed_count += 1
                total_slots += slots
                print(f"  [{i}/{len(unparsed)}] ✓ {team.description[:40]}... ({slots} slots)")
            except Exception as e:
                errors += 1
                print(f"  [{i}/{len(unparsed)}] ✗ {team.description[:40]}... - Error: {e}")
        
        print(f"\n  Summary:")
        print(f"    ✓ Teams parsed: {parsed_count}")
        print(f"    ✓ Total slots: {total_slots}")
        if errors:
            print(f"    ✗ Errors: {errors}")


async def parse_only(regulation: str, limit: int = 100):
    """Only parse Pokepastes for existing teams (no Google Sheets sync)."""
    print(f"\n{'='*60}")
    print(f"Parsing Pokepastes for Regulation {regulation}")
    print(f"{'='*60}")
    
    async for session in get_session():
        service = BenchmarkService(session)
        
        teams = await service.get_teams_with_slots(
            regulation, limit=limit, offset=0, parsed_only=False
        )
        
        unparsed = [t for t in teams if not t.is_parsed and t.pokepaste_url]
        print(f"Found {len(unparsed)} unparsed teams")
        
        parsed_count = 0
        total_slots = 0
        
        for i, team in enumerate(unparsed, 1):
            try:
                slots = await service.parse_and_create_slots(team)
                parsed_count += 1
                total_slots += slots
                print(f"  [{i}/{len(unparsed)}] ✓ {team.description[:50]}... ({slots} slots)")
            except Exception as e:
                print(f"  [{i}/{len(unparsed)}] ✗ Error: {e}")
        
        print(f"\n✓ Parsed {parsed_count} teams, created {total_slots} slots")


async def main():
    parser = argparse.ArgumentParser(
        description="Sync benchmark teams and parse Pokepastes"
    )
    parser.add_argument(
        "--regulation", "-r",
        choices=REGULATIONS,
        help="Regulation to sync (I, H, G, F)"
    )
    parser.add_argument(
        "--all", "-a",
        action="store_true",
        help="Sync all regulations"
    )
    parser.add_argument(
        "--months-back", "-m",
        type=int,
        default=3,
        help="Only sync teams from last N months (default: 3)"
    )
    parser.add_argument(
        "--parse-only", "-p",
        action="store_true",
        help="Only parse Pokepastes, don't fetch new teams"
    )
    parser.add_argument(
        "--no-parse",
        action="store_true",
        help="Don't parse Pokepastes, only sync team metadata"
    )
    parser.add_argument(
        "--limit", "-l",
        type=int,
        default=100,
        help="Max teams to parse in parse-only mode (default: 100)"
    )
    
    args = parser.parse_args()
    
    if not args.regulation and not args.all:
        parser.error("Either --regulation or --all is required")
    
    regulations = REGULATIONS if args.all else [args.regulation]
    
    print("=" * 60)
    print("BENCHMARK TEAMS SYNC")
    print("=" * 60)
    print(f"Regulations: {', '.join(regulations)}")
    print(f"Months back: {args.months_back}")
    print(f"Parse slots: {not args.no_parse}")
    
    for reg in regulations:
        if args.parse_only:
            await parse_only(reg, limit=args.limit)
        else:
            await sync_regulation(reg, args.months_back, parse_slots=not args.no_parse)
    
    print("\n" + "=" * 60)
    print("SYNC COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
