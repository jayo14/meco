"""`python -m app.learning.export > outcomes.jsonl`: every settled call, one JSON per line."""
import asyncio
import json
import sys

from sqlalchemy import select

from app.database.models import LearningSample
from app.database.session import SessionLocal


async def main() -> None:
    async with SessionLocal() as session:
        rows = await session.scalars(
            select(LearningSample)
            .where(LearningSample.net_return_pct.is_not(None))
            .order_by(LearningSample.decided_at)
        )
        for s in rows:
            sys.stdout.write(
                json.dumps(
                    {
                        "mint": s.mint_address,
                        "decided_at": s.decided_at.isoformat(),
                        "features": s.features,
                        "rules_wanted_to_buy": s.candidate,
                        "net_return_pct": s.net_return_pct,
                    }
                )
                + "\n"
            )


if __name__ == "__main__":
    asyncio.run(main())
