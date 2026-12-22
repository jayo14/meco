"""The numeric model, and the test it must pass before it may block a buy."""
import hashlib
import json
from dataclasses import dataclass
from statistics import mean, stdev

import lightgbm as lgb
import numpy as np

MIN_TRAINING_SAMPLES = 200
MIN_JUDGED_CALLS = 100
MIN_KEPT = 30
MIN_REJECTED = 20
MIN_GAIN_PCT = 1.0


@dataclass(frozen=True)
class Model:
    names: list[str]
    threshold: float
    text: str  # LightGBM's own text format: loading it runs no code

    def score(self, features: dict[str, float | None]) -> float:
        booster = lgb.Booster(model_str=self.text)
        return float(booster.predict(_matrix([features], self.names))[0])


def _matrix(rows: list[dict], names: list[str]) -> np.ndarray:
    return np.array(
        [[np.nan if row.get(n) is None else row[n] for n in names] for row in rows], dtype=float
    )


def train(features: list[dict], returns: list[float]) -> Model | None:
    """None until there is enough data with both winners and losers."""
    labels = [int(r > 0) for r in returns]
    if len(labels) < MIN_TRAINING_SAMPLES or len(set(labels)) < 2:
        return None
    names = sorted({name for row in features for name in row})
    booster = lgb.train(
        {
            "objective": "binary", "num_leaves": 7, "min_data_in_leaf": 20,
            "learning_rate": 0.05, "seed": 1, "deterministic": True, "verbosity": -1,
        },
        lgb.Dataset(_matrix(features, names), label=labels),
        num_boost_round=100,
    )
    return Model(names, threshold=mean(labels), text=booster.model_to_string())


def dataset_hash(features: list[dict], returns: list[float]) -> str:
    return hashlib.sha256(json.dumps([features, returns], sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Verdict:
    calls: int
    kept: int
    all_return_pct: float | None
    kept_return_pct: float | None
    may_block: bool


def assess(results: list[tuple[bool, float]]) -> Verdict:
    """
    `results` holds (model approved, net return) for calls the rules wanted to buy, each scored
    before its outcome was known. The model may block only if what it approved did better than
    everything, by more than chance would easily explain.
    """
    every = [r for _, r in results]
    kept = [r for approved, r in results if approved]
    may_block = False
    if (
        len(every) >= MIN_JUDGED_CALLS
        and len(kept) >= MIN_KEPT
        and len(every) - len(kept) >= MIN_REJECTED
    ):
        noise = stdev(every) / len(kept) ** 0.5
        may_block = mean(kept) - mean(every) > max(MIN_GAIN_PCT, noise)
    return Verdict(
        len(every),
        len(kept),
        round(mean(every), 2) if every else None,
        round(mean(kept), 2) if kept else None,
        may_block,
    )
