import pytest

from app.decision.config import HardRiskRuleConfig
from app.decision.hard_rules import evaluate_hard_risk_rules
from app.decision.models import TokenDecisionInput


@pytest.mark.parametrize(
    "security",
    [{"permanent_delegate": "Delegate111"}, {"blocking_extensions": ["transfer_hook"]}],
)
def test_tokens_the_issuer_can_seize_or_block_are_rejected(security):
    token = TokenDecisionInput(
        mint_address="Mint111", security_findings=security, liquidity_pool={"liquidity_usd": 50_000}
    )

    codes = [v.rule_code for v in evaluate_hard_risk_rules(token, HardRiskRuleConfig())]

    assert codes == ["HR-DANGEROUS-TOKEN-EXTENSION"]
