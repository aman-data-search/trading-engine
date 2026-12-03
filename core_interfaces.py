"""
Module: Core Abstract System Interfaces (V2.0 Architecture)
File Name: core_interfaces.py
Role: Enforces decoupled architectural contracts across data ingestion, execution, and strategy alpha generation.
Directives: Complete-File Rule, Type-Hinted Schema Definitions, Zero-Boilerplate
"""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional


class DataHandler(ABC):
    @abstractmethod
    def get_next_bar(self):
        """Retrieves or emits the next streaming market bar interval."""
        pass


class ExecutionHandler(ABC):
    @abstractmethod
    def get_current_equity(self, current_prices: Dict[str, float]) -> float:
        """Calculates real-time portfolio valuation across all holdings."""
        pass

    @abstractmethod
    def execute_order(self, symbol: str, signal: int, price: float, target_units: float, is_liquid: bool = True, date: str = ""):
        """Submits an order differential or simulation fill request to the broker layer."""
        pass


class Strategy(ABC):
    @abstractmethod
    def generate_signal(self, current_bar: Dict[str, Any], allocated_equity: float) -> Dict[str, Any]:
        """
        Evaluates incoming candle/market snapshot data and computes desired signed target units
        based on the partitioned capital budget allocated to this asset.

        Parameters:
        -----------
        current_bar : Dict[str, Any]
            Completed candle dictionary containing OHLCV, indicators, and metadata.
        allocated_equity : float
            Assigned capital budget slice ($C_{i, t}$) for position sizing.

        Returns:
        --------
        Dict[str, Any]
            Standardized execution payload:
            {
                "target_units": float,        # Signed desired units (+U: Long, -U: Short, 0.0: Flat)
                "stop_loss": Optional[float],
                "take_profit": Optional[float]
            }
        """
        pass


class PortfolioStrategy(ABC):
    """
    Cross-Sectional Portfolio Strategy Abstract Interface.
    Evaluates entire multi-asset universe snapshots simultaneously to support
    Cross-Sectional Momentum, N-Asset Stat-Arb, and Relative Strength Ranking.
    """
    @abstractmethod
    def generate_signals(
        self, 
        completed_bars: Dict[str, Dict[str, Any]], 
        portfolio_equity: float, 
        allocated_budgets: Dict[str, float]
    ) -> Dict[str, float]:
        """
        Evaluates completed candles across all universe assets simultaneously
        and computes a dictionary of signed target units per instrument.

        Parameters:
        -----------
        completed_bars : Dict[str, Dict[str, Any]]
            Dictionary mapping symbol -> completed candle dictionary containing OHLCV and metadata.
        portfolio_equity : float
            Total mark-to-market portfolio equity valuation.
        allocated_budgets : Dict[str, float]
            Assigned capital budget slice per symbol ($C_{i, t}$) computed via risk parity / inverse volatility.

        Returns:
        --------
        Dict[str, float]
            Standardized execution dictionary mapping:
            {
                symbol: signed_target_units  # (+U: Long, -U: Short, 0.0: Flat)
            }
        """
        pass