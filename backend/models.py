"""Imports every model module so that ``Base.metadata`` is complete."""

from backend.core import platform_models
from backend.core.db import Base
from backend.modules.ai_research import models as ai_models
from backend.modules.alerts import models as alert_models
from backend.modules.backtesting import models as backtest_models
from backend.modules.charts import models as chart_models
from backend.modules.decisions import models as decision_models
from backend.modules.entitlements import models as entitlement_models
from backend.modules.identity import models as identity_models
from backend.modules.instruments import models as instrument_models
from backend.modules.journal import models as journal_models
from backend.modules.learning import models as learning_models
from backend.modules.market_data import macro as macro_models
from backend.modules.market_data import models as market_models
from backend.modules.market_regime import models as regime_models
from backend.modules.notifications import models as notification_models
from backend.modules.paper_trading import models as paper_models
from backend.modules.portfolio import models as portfolio_models
from backend.modules.replay import models as replay_models
from backend.modules.risk import models as risk_models
from backend.modules.strategies import models as strategy_models
from backend.modules.watchlists import models as watchlist_models

__all__ = [
    "Base", "ai_models", "alert_models", "backtest_models", "chart_models", "decision_models", "entitlement_models", "identity_models",
    "instrument_models", "journal_models", "learning_models", "macro_models", "market_models", "notification_models",
    "paper_models", "platform_models", "portfolio_models", "regime_models", "replay_models", "risk_models",
    "strategy_models", "watchlist_models",
]  # fmt: skip
