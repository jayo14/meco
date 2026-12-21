import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete

from app.database.models import Token, TokenMarketSnapshot
from app.database.session import SessionLocal
from app.decision.bridge import build_decision_input_from_db
from app.decision.config import DecisionEngineConfig
from app.decision.hard_rules import evaluate_hard_risk_rules


def _token(mint: str, deployer: str, seen: datetime) -> Token:
    return Token(
        mint_address=mint,
        deployer_address=deployer,
        first_discovered_at=seen,
        first_discovery_source="pumpportal",
        created_at=seen,
        updated_at=seen,
    )


async def test_deployer_with_a_collapsed_earlier_token_is_rejected():
    now = datetime.now(timezone.utc)
    deployer = f"DEP{uuid.uuid4().hex}"[:44]
    old = _token(f"OLD{uuid.uuid4().hex}"[:44], deployer, now - timedelta(hours=2))
    new = _token(f"NEW{uuid.uuid4().hex}"[:44], deployer, now - timedelta(minutes=5))

    async with SessionLocal() as s:
        s.add_all([old, new])
        await s.flush()
        for minutes, liquidity in ((100, 20_000.0), (60, 500.0)):
            seen = now - timedelta(minutes=minutes)
            s.add(
                TokenMarketSnapshot(
                    token_id=old.id,
                    mint_address=old.mint_address,
                    liquidity_usd=liquidity,
                    observed_at=seen,
                    created_at=seen,
                )
            )
        await s.commit()

    try:
        async with SessionLocal() as s:
            data = await build_decision_input_from_db(s, new.mint_address)
            # as of 90 minutes ago the collapse had not been observed yet
            earlier = await build_decision_input_from_db(
                s, new.mint_address, as_of=now - timedelta(minutes=90)
            )
        assert data.deployer_intelligence["known_rug_count"] == 1
        assert earlier.deployer_intelligence["known_rug_count"] == 0
        assert data.deployer_intelligence["total_deployed_tokens"] == 2
        violations = evaluate_hard_risk_rules(data, DecisionEngineConfig().hard_rules)
        codes = {v.rule_code for v in violations}
        assert "HR-MALICIOUS-DEPLOYER" in codes
    finally:
        async with SessionLocal() as s:
            await s.execute(
                delete(TokenMarketSnapshot).where(TokenMarketSnapshot.token_id == old.id)
            )
            await s.execute(delete(Token).where(Token.id.in_([old.id, new.id])))
            await s.commit()
