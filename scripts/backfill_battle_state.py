"""
Backfill Script - Process existing replays into battle state tables.

Usage:
    python -m scripts.backfill_battle_state [--limit N]
"""
import asyncio
import argparse
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from core.models.replay import Replay
from core.services.event_parser import process_replay_state
from core.services.training_exporter import export_training_rows


async def backfill_replays(
    session_maker,
    limit: int | None = None,
    verbose: bool = True,
) -> dict[str, int]:
    """
    Backfill all existing replays with battle state data.
    
    Returns counts of processed replays and errors.
    """
    async with session_maker() as session:
        # Count total replays
        count_result = await session.execute(select(func.count(Replay.id)))
        total = count_result.scalar()
        
        if verbose:
            print(f"Found {total} replays to process")
        
        # Fetch replay IDs
        query = select(Replay.id).order_by(Replay.created_at.desc())
        if limit:
            query = query.limit(limit)
        
        result = await session.execute(query)
        replay_ids = [row[0] for row in result.all()]
    
    processed = 0
    errors = 0
    total_events = 0
    total_turn_states = 0
    total_training_rows = 0
    
    for i, replay_id in enumerate(replay_ids):
        try:
            async with session_maker() as session:
                # Process replay state
                counts = await process_replay_state(session, replay_id)
                total_events += counts["events"]
                total_turn_states += counts["turn_states"]
                
                # Export training rows
                training_count = await export_training_rows(session, replay_id)
                total_training_rows += training_count
                
                processed += 1
                
                if verbose and (i + 1) % 10 == 0:
                    print(f"Processed {i + 1}/{len(replay_ids)} replays...")
        
        except Exception as e:
            errors += 1
            if verbose:
                print(f"Error processing replay {replay_id}: {e}")
    
    if verbose:
        print(f"\n=== Backfill Complete ===")
        print(f"Processed: {processed}")
        print(f"Errors: {errors}")
        print(f"Total events: {total_events}")
        print(f"Total turn states: {total_turn_states}")
        print(f"Total training rows: {total_training_rows}")
    
    return {
        "processed": processed,
        "errors": errors,
        "events": total_events,
        "turn_states": total_turn_states,
        "training_rows": total_training_rows,
    }


async def main():
    parser = argparse.ArgumentParser(description="Backfill battle state tables")
    parser.add_argument("--limit", type=int, help="Limit number of replays to process")
    parser.add_argument("--quiet", action="store_true", help="Suppress output")
    args = parser.parse_args()
    
    # Import database config
    import os
    from dotenv import load_dotenv
    load_dotenv()
    
    database_url = os.getenv("DATABASE_URL", "")
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    
    engine = create_async_engine(database_url, echo=False)
    session_maker = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    await backfill_replays(
        session_maker,
        limit=args.limit,
        verbose=not args.quiet,
    )
    
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
