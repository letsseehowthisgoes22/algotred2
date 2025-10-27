"""
Enhanced Trade Executor with Smart Execution
Drop-in replacement for your existing trade_executor.py
"""

import logging
from ib_insync import IB
from typing import Dict, Optional
from utils.smart_execution_integration import IntegratedSmartExecutor

logger = logging.getLogger(__name__)


class EnhancedTradeExecutor:
    """
    Enhanced version of TradeExecutor with smart execution
    Compatible with all your existing strategies
    """

    def __init__(self, ib: IB, account_value: float, use_smart_execution: bool = True):
        """
        Args:
            ib: IB connection
            account_value: Account size
            use_smart_execution: Enable smart execution (default: True)
        """
        self.ib = ib
        self.account_value = account_value
        self.use_smart_execution = use_smart_execution

        # Initialize smart executor if enabled
        if self.use_smart_execution:
            self.smart_executor = IntegratedSmartExecutor(
                ib,
                config={
                    'stock': {
                        'max_spread_pct': 0.5,
                        'max_wait': 3.0,
                        'reorder_interval': 0.3,
                        'max_attempts': 8
                    },
                    'options': {
                        'max_spread_pct': 15.0,
                        'max_wait': 8.0,
                        'reorder_interval': 1.0,
                        'max_attempts': 6
                    }
                }
            )
            logger.info("Smart execution enabled")
        else:
            self.smart_executor = None
            logger.info("Using standard execution")

    def execute_stock_trade(self, symbol: str, side: str, quantity: int,
                           limit_price: Optional[float] = None, urgency: str = "medium"):
        """
        Execute stock trade (compatible with your existing code)

        Args:
            symbol: Stock symbol
            side: 'buy' or 'sell'
            quantity: Number of shares
            limit_price: Optional limit price
            urgency: 'low', 'medium', 'high', or 'urgent'
        """

        if self.use_smart_execution and self.smart_executor:
            # Use smart execution
            result = self.smart_executor.execute_stock_order(
                symbol=symbol,
                side=side,
                quantity=quantity,
                urgency=urgency,
                limit_price=limit_price
            )

            logger.info(f"Smart execution result: {result.message}")
            return result
        else:
            # Fallback to your existing logic
            return self._legacy_stock_execution(symbol, side, quantity, limit_price)

    def execute_option_trade(self, symbol: str, strike: float, expiration,
                            option_type: str, side: str, quantity: int,
                            limit_price: Optional[float] = None, urgency: float = 0.5):
        """
        Execute options trade (compatible with your existing code)
        """

        if self.use_smart_execution and self.smart_executor:
            result = self.smart_executor.execute_option_order(
                symbol=symbol,
                strike=strike,
                expiration=expiration,
                option_type=option_type,
                side=side,
                quantity=quantity,
                urgency=urgency,
                limit_price=limit_price
            )

            logger.info(f"Smart options execution result: {result.message}")
            return result
        else:
            return self._legacy_option_execution(symbol, strike, expiration,
                                                 option_type, side, quantity, limit_price)

    def _legacy_stock_execution(self, symbol, side, quantity, limit_price):
        """Your existing stock execution logic"""
        # Keep your original code here as fallback
        pass

    def _legacy_option_execution(self, symbol, strike, expiration, option_type,
                                 side, quantity, limit_price):
        """Your existing options execution logic"""
        # Keep your original code here as fallback
        pass

    def get_execution_stats(self) -> Dict:
        """Get execution performance stats"""
        if self.smart_executor:
            return self.smart_executor.get_performance_metrics()
        return {}