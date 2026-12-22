"""Meco quantitative research, backtesting, and machine learning package."""

from app.research.backtest import (
    BacktestEngine,
    BacktestExecutionConfig,
    BacktestResult,
    SimulatedTrade,
)
from app.research.dataset import (
    DatasetManifest,
    PointInTimeDatasetBuilder,
    PointInTimeFeatures,
)
from app.research.experimentation import (
    ExperimentRegistry,
    ExperimentRun,
    ExperimentStatus,
    ModelArtifactRecord,
    StrategyVersionRecord,
)
from app.research.labels import (
    TargetLabelComputer,
    TargetLabels,
)
from app.research.leakage import (
    DataLeakageGuard,
    LeakageAuditReport,
    SplitResult,
)
from app.research.learning import (
    LearningInsightsReport,
    PaperTradingLearner,
    TradeDiagnosis,
)
from app.research.metrics import (
    PerformanceEvaluator,
    PerformanceSliceSummary,
    QuantitativeReport,
)
from app.research.models_ml import (
    BaseMLModel,
    GradientBoostingModel,
    HeuristicRuleBaseline,
    LogisticRegressionModel,
    MajorityClassBaseline,
    ModelEvaluationReport,
    RandomBaseline,
    RandomForestModel,
)
from app.research.promotion import (
    ChampionChallengerGateway,
    PromotionAuditRecord,
    PromotionEvaluationResult,
    PromotionGateCriteria,
    PromotionStatus,
)

__all__ = [
    "BacktestEngine",
    "BacktestExecutionConfig",
    "BacktestResult",
    "BaseMLModel",
    "ChampionChallengerGateway",
    "DataLeakageGuard",
    "DatasetManifest",
    "ExperimentRegistry",
    "ExperimentRun",
    "ExperimentStatus",
    "GradientBoostingModel",
    "HeuristicRuleBaseline",
    "LeakageAuditReport",
    "LearningInsightsReport",
    "LogisticRegressionModel",
    "MajorityClassBaseline",
    "ModelArtifactRecord",
    "ModelEvaluationReport",
    "PaperTradingLearner",
    "PerformanceEvaluator",
    "PerformanceSliceSummary",
    "PointInTimeDatasetBuilder",
    "PointInTimeFeatures",
    "PromotionAuditRecord",
    "PromotionEvaluationResult",
    "PromotionGateCriteria",
    "PromotionStatus",
    "QuantitativeReport",
    "RandomBaseline",
    "RandomForestModel",
    "SimulatedTrade",
    "SplitResult",
    "StrategyVersionRecord",
    "TargetLabelComputer",
    "TargetLabels",
    "TradeDiagnosis",
]
