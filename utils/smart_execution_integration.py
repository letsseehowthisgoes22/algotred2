"""
Integration layer for Smart Execution Engine
Connects the execution engine to your existing trading system
"""

import logging
from typing import Dict, Optional, Literal
from ib_insync import IB, Stock, Option
from utils.smart_execution import (
    SmartExecutionEngine,
    ExecutionConfig,
    ExecutionStrategy as StockExecutionStrategy
)
from utils.options_smart_execution import (
    OptionsSmartExecutionEngine,
    OptionsExecutionConfig,
    OptionsExecutionStrategy,
    OptionContract,
    OptionType
)
from datetime import date

logger = logging.getLogger(__name__)


class IntegratedSmartExecutor:
    """
    Smart execution engine integrated with your existing system
    Drop-in replacement for basic order submission with intelligent execution
    """

    def __init__(self, ib: IB, config: Optional[Dict] = None):
        """
        Args:
            ib: Your existing IB connection
            config: Optional config dict with 'stock' and 'options' sections
        """
        self.ib = ib

        # Initialize stock execution engine
        stock_config = self._create_stock_config(config.get('stock', {}) if config else {})
        self.stock_engine = SmartExecutionEngine(stock_config)

        # Initialize options execution engine
        options_config = self._create_options_config(config.get('options', {}) if config else {})
        self.options_engine = OptionsSmartExecutionEngine(options_config)

        logger.info("Smart execution engines initialized")

    def _create_stock_config(self, custom_config: Dict) -> ExecutionConfig:
        """Create stock execution config with sensible defaults"""
        return ExecutionConfig(
            max_spread_percentage=custom_config.get('max_spread_pct', 0.5),
            price_improvement_ticks=custom_config.get('price_improvement', 1),
            tick_size=0.01,
            max_wait_time=custom_config.get('max_wait', 3.0),
            reorder_interval=custom_config.get('reorder_interval', 0.3),
            slice_interval=custom_config.get('slice_interval', 0.2),
            max_order_size=custom_config.get('max_order_size', 100),
            max_slippage_percentage=custom_config.get('max_slippage', 0.5),
            max_attempts=custom_config.get('max_attempts', 8),
            default_strategy=StockExecutionStrategy.AGGRESSIVE
        )

    def _create_options_config(self, custom_config: Dict) -> OptionsExecutionConfig:
        """Create options execution config"""
        return OptionsExecutionConfig(
            min_price_increment=custom_config.get('tick_size', 0.05),
            max_spread_percentage=custom_config.get('max_spread_pct', 15.0),
            max_spread_dollars=custom_config.get('max_spread_dollars', 0.50),
            max_wait_time=custom_config.get('max_wait', 8.0),
            reorder_interval=custom_config.get('reorder_interval', 1.0),
            max_contracts_per_order=custom_config.get('max_contracts', 10),
            max_attempts=custom_config.get('max_attempts', 6),
            default_strategy=OptionsExecutionStrategy.MID_PRICE
        )

    # ============================================================
    # STOCK EXECUTION METHODS
    # ============================================================

    def execute_stock_order(
        self,
        symbol: str,
        side: Literal["buy", "sell"],
        quantity: int,
        urgency: Literal["low", "medium", "high", "urgent"] = "medium",
        limit_price: Optional[float] = None
    ):
        """
        Execute stock order with smart execution

        Args:
            symbol: Stock symbol
            side: 'buy' or 'sell'
            quantity: Number of shares
            urgency: Execution urgency level
            limit_price: Hard limit price (optional)

        Returns:
            ExecutionResult
        """

        # Map urgency to strategy
        strategy_map = {
            "low": StockExecutionStrategy.PASSIVE,
            "medium": StockExecutionStrategy.MODERATE,
            "high": StockExecutionStrategy.AGGRESSIVE,
            "urgent": StockExecutionStrategy.URGENT
        }

        strategy = strategy_map.get(urgency, StockExecutionStrategy.MODERATE)

        logger.info(f"Executing {side} {quantity} {symbol} with {urgency} urgency")

        return self.stock_engine.execute_order(
            symbol=symbol,
            side=side,
            quantity=quantity,
            market_data_func=lambda s: self._get_stock_market_data(s),
            order_submit_func=lambda **kwargs: self._submit_stock_order(**kwargs),
            order_cancel_func=lambda order_id: self._cancel_order(order_id),
            order_status_func=lambda order_id: self._get_order_status(order_id),
            strategy=strategy,
            limit_price=limit_price
        )

    # ============================================================
    # OPTIONS EXECUTION METHODS
    # ============================================================

    def execute_option_order(
        self,
        symbol: str,
        strike: float,
        expiration: date,
        option_type: Literal["call", "put"],
        side: Literal["buy_to_open", "sell_to_open", "buy_to_close", "sell_to_close"],
        quantity: int,
        urgency: float = 0.5,
        limit_price: Optional[float] = None
    ):
        """
        Execute options order with smart execution

        Args:
            symbol: Underlying symbol
            strike: Strike price
            expiration: Expiration date
            option_type: 'call' or 'put'
            side: Order side
            quantity: Number of contracts
            urgency: 0.0 (patient) to 1.0 (urgent)
            limit_price: Hard limit price (optional)

        Returns:
            OptionsExecutionResult
        """

        # Create contract
        contract = OptionContract(
            symbol=symbol,
            strike=strike,
            expiration=expiration,
            option_type=OptionType.CALL if option_type.lower() == "call" else OptionType.PUT,
            contract_symbol=self._format_occ_symbol(symbol, strike, expiration, option_type)
        )

        # Determine strategy based on urgency
        if urgency < 0.3:
            strategy = OptionsExecutionStrategy.MARKET_MAKER
        elif urgency < 0.5:
            strategy = OptionsExecutionStrategy.MID_PRICE
        elif urgency < 0.7:
            strategy = OptionsExecutionStrategy.AGGRESSIVE
        else:
            strategy = OptionsExecutionStrategy.URGENT

        logger.info(f"Executing {side} {quantity} {contract} with urgency {urgency}")

        return self.options_engine.execute_option_order(
            contract=contract,
            side=side,
            quantity=quantity,
            market_data_func=lambda cs: self._get_option_market_data(cs),
            order_submit_func=lambda **kwargs: self._submit_option_order(**kwargs),
            order_cancel_func=lambda order_id: self._cancel_order(order_id),
            order_status_func=lambda order_id: self._get_order_status(order_id),
            strategy=strategy,
            urgency=urgency,
            limit_price=limit_price
        )

    # ============================================================
    # IB-SPECIFIC HELPER METHODS
    # ============================================================

    def _get_stock_market_data(self, symbol: str) -> Dict:
        """Get real-time stock market data from IB"""
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)

            # Request market data
            self.ib.reqMktData(contract, '', False, False)
            self.ib.sleep(0.5)

            ticker = self.ib.ticker(contract)

            return {
                'bid': float(ticker.bid) if ticker.bid else 0,
                'ask': float(ticker.ask) if ticker.ask else 0,
                'bid_size': int(ticker.bidSize) if ticker.bidSize else 0,
                'ask_size': int(ticker.askSize) if ticker.askSize else 0,
                'last': float(ticker.last) if ticker.last else 0,
                'volume': int(ticker.volume) if ticker.volume else 0
            }

        except Exception as e:
            logger.error(f"Error getting market data for {symbol}: {e}")
            raise

    def _get_option_market_data(self, contract_symbol: str) -> Dict:
        """Get real-time options market data from IB"""
        try:
            # Parse OCC symbol to create IB contract
            # Format: AAPL251219C00185000
            underlying = contract_symbol[:contract_symbol.find(contract_symbol[6])]

            contract = Option(underlying, 'SMART')
            # You'll need to set strike, expiration, right based on OCC format

            self.ib.qualifyContracts(contract)
            self.ib.reqMktData(contract, '', False, False)
            self.ib.sleep(0.5)

            ticker = self.ib.ticker(contract)

            return {
                'bid': float(ticker.bid) if ticker.bid else 0,
                'ask': float(ticker.ask) if ticker.ask else 0,
                'bid_size': int(ticker.bidSize) if ticker.bidSize else 0,
                'ask_size': int(ticker.askSize) if ticker.askSize else 0,
                'last': float(ticker.last) if ticker.last else 0,
                'volume': int(ticker.volume) if ticker.volume else 0,
                'open_interest': int(ticker.option_open_interest) if hasattr(ticker, 'option_open_interest') else 0,
                'implied_volatility': float(ticker.impliedVolatility) if hasattr(ticker, 'impliedVolatility') else 0.3,
                'delta': float(ticker.delta) if hasattr(ticker, 'delta') else None,
                'gamma': float(ticker.gamma) if hasattr(ticker, 'gamma') else None,
                'theta': float(ticker.theta) if hasattr(ticker, 'theta') else None,
                'vega': float(ticker.vega) if hasattr(ticker, 'vega') else None
            }

        except Exception as e:
            logger.error(f"Error getting option data for {contract_symbol}: {e}")
            raise

    def _submit_stock_order(self, symbol: str, side: str, quantity: int,
                           order_type: str, limit_price: float) -> str:
        """Submit stock order to IB"""
        try:
            from ib_insync import LimitOrder

            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)

            order = LimitOrder(
                action='BUY' if side == 'buy' else 'SELL',
                totalQuantity=quantity,
                lmtPrice=limit_price
            )

            trade = self.ib.placeOrder(contract, order)
            self.ib.sleep(0.1)

            return str(trade.order.orderId)

        except Exception as e:
            logger.error(f"Error submitting stock order: {e}")
            raise

    def _submit_option_order(self, contract_symbol: str, side: str, quantity: int,
                            order_type: str, limit_price: float) -> str:
        """Submit options order to IB"""
        try:
            from ib_insync import LimitOrder

            # Create option contract from OCC symbol
            # This is simplified - you'll need proper OCC parsing
            underlying = contract_symbol[:4]  # e.g., "AAPL"

            contract = Option(underlying, 'SMART')
            self.ib.qualifyContracts(contract)

            action_map = {
                'buy_to_open': 'BUY',
                'sell_to_open': 'SELL',
                'buy_to_close': 'BUY',
                'sell_to_close': 'SELL'
            }

            order = LimitOrder(
                action=action_map.get(side, 'BUY'),
                totalQuantity=quantity,
                lmtPrice=limit_price
            )

            trade = self.ib.placeOrder(contract, order)
            self.ib.sleep(0.1)

            return str(trade.order.orderId)

        except Exception as e:
            logger.error(f"Error submitting option order: {e}")
            raise

    def _cancel_order(self, order_id: str) -> bool:
        """Cancel an order"""
        try:
            # Find the trade by order ID
            for trade in self.ib.openTrades():
                if str(trade.order.orderId) == order_id:
                    self.ib.cancelOrder(trade.order)
                    return True
            return False

        except Exception as e:
            logger.warning(f"Error canceling order {order_id}: {e}")
            return False

    def _get_order_status(self, order_id: str) -> Dict:
        """Get order status"""
        try:
            for trade in self.ib.trades():
                if str(trade.order.orderId) == order_id:
                    status_map = {
                        'Filled': 'filled',
                        'PartiallyFilled': 'partially_filled',
                        'Cancelled': 'cancelled',
                        'Submitted': 'new',
                        'PreSubmitted': 'new'
                    }

                    return {
                        'status': status_map.get(trade.orderStatus.status, 'new'),
                        'filled_qty': int(trade.orderStatus.filled),
                        'avg_fill_price': float(trade.orderStatus.avgFillPrice) if trade.orderStatus.avgFillPrice else 0
                    }

            return {'status': 'unknown', 'filled_qty': 0, 'avg_fill_price': 0}

        except Exception as e:
            logger.error(f"Error getting order status: {e}")
            raise

    def _format_occ_symbol(self, symbol: str, strike: float, expiration: date,
                          option_type: str) -> str:
        """Format option contract as OCC symbol"""
        # OCC format: AAPL  251219C00185000
        # symbol (6 chars padded), YYMMDD, C/P, price (8 digits)
        symbol_padded = symbol.ljust(6)
        exp_str = expiration.strftime('%y%m%d')
        right = 'C' if option_type.lower() == 'call' else 'P'
        strike_str = f"{int(strike * 1000):08d}"

        return f"{symbol_padded}{exp_str}{right}{strike_str}"

    def get_performance_metrics(self) -> Dict:
        """Get combined performance metrics"""
        stock_metrics = self.stock_engine.get_performance_metrics()
        options_metrics = self.options_engine.get_performance_metrics()

        return {
            'stocks': stock_metrics,
            'options': options_metrics,
            'combined': {
                'total_executions': stock_metrics.get('total_executions', 0) + options_metrics.get('total_executions', 0),
                'avg_slippage_pct': (stock_metrics.get('avg_slippage_pct', 0) + options_metrics.get('avg_slippage_pct', 0)) / 2
            }
        }