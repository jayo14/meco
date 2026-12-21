# 4. Self-improvement

## The loop
1. **Record** every call, including skipped ones: features at decision time, the decision, and
   prices afterwards. Skipped tokens teach as much as bought ones.
2. **Label** automatically: did it reach the target before the stop, net of costs.
3. **Train** nightly: LightGBM on features known at decision time (no leakage).
4. **Evaluate** walk-forward on later data only, with real costs and execution delay.
5. **Shadow**: a challenger scores live calls without trading.
6. **Promote** if it beats the champion by a margin on enough trades; roll back automatically if
   live results fall below its evaluation band.

`app/research` already has labels, leakage checks, backtest and a promotion gate. The work is
connecting them to the live decision path, not writing them again.

## What learning may change
Model weights and score thresholds. It may **never** change money limits, safety rules or the
signer, and it may not turn live mode on.

## Fine-tuning the LLM
Not now. There are a few hundred examples, a fine-tuned LLM is weak at this kind of numeric
prediction, and support differs across providers. The numeric model is what learns. The learner
exports outcome data as JSONL; revisit fine-tuning for narrow text tasks (classifying call
messages) after several thousand labelled examples, and keep it only if it beats the prompt.

## Where an edge might come from (to test, not assume)
- Several channels, each scored by its own track record.
- Earlier signals: on-chain launches and wallets that buy early and are often right.
- Creator history.
- Faster entry and much faster exit.
- Skipping: a filter that avoids collapses has value even if it predicts no winners.
