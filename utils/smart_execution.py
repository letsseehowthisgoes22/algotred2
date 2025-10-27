"""
Smart Order Execution Engine
Optimizes trade entry and exit prices through intelligent limit order placement
and dynamic price improvement strategies.
"""

import time
import logging
from typing import Dict, List, Optional, Tuple, Literal
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import numpy as np

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ExecutionStrategy(Enum):
    """Execution strategies with varying aggressiveness"""
    PASSIVE = "passive"  # Join bid/ask, wait for fill
    MODERATE = "moderate"  # Slight price improvement, moderate urgency
    AGGRESSIVE = "aggressive"  # Cross spread partially for faster fills
    URGENT = "urgent"  # Market-like execution with limit protection


class OrderStatus(Enum):
    """Order execution status"""
    PENDING = "pending"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass
class MarketDepth:
    """Market depth information"""
    bid: float
    ask: float
    bid_size: int
    ask_size: int
    last_price: float
    volume: int
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def spread(self) -> float:
        """Calculate bid-ask spread"""
        return self.ask - self.bid

    @property
    def spread_percentage(self) -> float:
        """Calculate spread as percentage of mid price"""
        mid = (self.bid + self.ask) / 2
        return (self.spread / mid) * 100 if mid > 0 else 0

    @property
    def mid_price(self) -> float:
        """Calculate mid price"""
        return (self.bid + self.ask) / 2

    @property
    def imbalance(self) -> float:
        """Calculate order book imbalance (-1 to 1)"""
        total = self.bid_size + self.ask_size
        if total == 0:
            return 0
        return (self.bid_size - self.ask_size) / total


@dataclass
class ExecutionConfig:
    """Configuration for smart execution"""
    # Price improvement settings
    max_spread_percentage: float = 0.5  # Max spread % to attempt limit orders
    price_improvement_ticks: int = 1  # Ticks to improve from bid/ask
    tick_size: float = 0.01  # Minimum price increment

    # Timing settings
    max_wait_time: float = 5.0  # Max seconds to wait for fill
    reorder_interval: float = 1.0  # Seconds between order adjustments
    slice_interval: float = 0.5  # Seconds between order slices

    # Order slicing
    max_order_size: int = 100  # Max shares per order
    min_slice_size: int = 10  # Minimum slice size

    # Execution aggressiveness
    default_strategy: ExecutionStrategy = ExecutionStrategy.MODERATE

    # Safety limits
    max_slippage_percentage: float = 1.0  # Max acceptable slippage
    max_attempts: int = 5  # Max order placement attempts

    # Market condition filters
    min_volume_threshold: int = 10000  # Minimum daily volume
    max_spread_for_passive: float = 0.2  # Max spread % for passive orders


@dataclass
class ExecutionResult:
    """Result of an order execution"""
    success: bool
    filled_quantity: int
    average_price: float
    target_price: float
    slippage: float
    slippage_percentage: float
    execution_time: float
    attempts: int
    status: OrderStatus
    message: str
    fills: List[Dict] = field(default_factory=list)


class SmartExecutionEngine:
    """
    Smart order execution engine for optimal fill prices
    """

    def __init__(self, config: Optional[ExecutionConfig] = None):
        self.config = config or ExecutionConfig()
        self.execution_history: List[ExecutionResult] = []
        self.active_orders: Dict[str, Dict] = {}

    def execute_order(
        self,
        symbol: str,
        side: Literal["buy", "sell"],
        quantity: int,
        market_data_func,
        order_submit_func,
        order_cancel_func,
        order_status_func,
        strategy: Optional[ExecutionStrategy] = None,
        limit_price: Optional[float] = None
    ) -> ExecutionResult:
        """
        Execute an order with optimal fill price strategy

        Args:
            symbol: Stock symbol
            side: 'buy' or 'sell'
            quantity: Total quantity to execute
            market_data_func: Function to get current market data
            order_submit_func: Function to submit orders
            order_cancel_func: Function to cancel orders
            order_status_func: Function to check order status
            strategy: Execution strategy to use
            limit_price: Optional hard limit price

        Returns:
            ExecutionResult with execution details
        """
        strategy = strategy or self.config.default_strategy
        start_time = time.time()

        logger.info(f"Starting smart execution: {side.upper()} {quantity} {symbol} - Strategy: {strategy.value}")

        try:
            # Get initial market data
            market_depth = self._get_market_depth(symbol, market_data_func)

            # Validate market conditions
            if not self._validate_market_conditions(market_depth):
                return ExecutionResult(
                    success=False,
                    filled_quantity=0,
                    average_price=0,
                    target_price=0,
                    slippage=0,
                    slippage_percentage=0,
                    execution_time=time.time() - start_time,
                    attempts=0,
                    status=OrderStatus.FAILED,
                    message="Market conditions unfavorable"
                )

            # Calculate target price
            target_price = self._calculate_target_price(
                market_depth, side, strategy, limit_price
            )

            # Determine if we need to slice the order
            order_slices = self._create_order_slices(quantity, market_depth)

            # Execute order slices
            fills = []
            total_filled = 0
            total_cost = 0
            attempts = 0

            for slice_qty in order_slices:
                if total_filled >= quantity:
                    break

                slice_result = self._execute_slice(
                    symbol=symbol,
                    side=side,
                    quantity=slice_qty,
                    target_price=target_price,
                    market_data_func=market_data_func,
                    order_submit_func=order_submit_func,
                    order_cancel_func=order_cancel_func,
                    order_status_func=order_status_func,
                    strategy=strategy,
                    limit_price=limit_price
                )

                attempts += slice_result['attempts']

                if slice_result['filled_qty'] > 0:
                    fills.append(slice_result)
                    total_filled += slice_result['filled_qty']
                    total_cost += slice_result['filled_qty'] * slice_result['avg_price']

                # Wait between slices
                if len(order_slices) > 1:
                    time.sleep(self.config.slice_interval)

            # Calculate results
            avg_price = total_cost / total_filled if total_filled > 0 else 0
            slippage = self._calculate_slippage(avg_price, target_price, side)
            slippage_pct = (abs(slippage) / target_price * 100) if target_price > 0 else 0

            success = total_filled >= quantity * 0.95  # 95% fill considered success
            status = OrderStatus.FILLED if total_filled == quantity else (
                OrderStatus.PARTIALLY_FILLED if total_filled > 0 else OrderStatus.FAILED
            )

            result = ExecutionResult(
                success=success,
                filled_quantity=total_filled,
                average_price=avg_price,
                target_price=target_price,
                slippage=slippage,
                slippage_percentage=slippage_pct,
                execution_time=time.time() - start_time,
                attempts=attempts,
                status=status,
                message=f"Filled {total_filled}/{quantity} shares at ${avg_price:.2f}",
                fills=fills
            )

            self.execution_history.append(result)

            logger.info(
                f"Execution complete: {result.filled_quantity}/{quantity} @ ${result.average_price:.2f} "
                f"(Slippage: {result.slippage_percentage:.3f}%, Time: {result.execution_time:.2f}s)"
            )

            return result

        except Exception as e:
            logger.error(f"Execution error: {str(e)}")
            return ExecutionResult(
                success=False,
                filled_quantity=0,
                average_price=0,
                target_price=0,
                slippage=0,
                slippage_percentage=0,
                execution_time=time.time() - start_time,
                attempts=attempts,
                status=OrderStatus.FAILED,
                message=f"Error: {str(e)}"
            )

    def _execute_slice(
        self,
        symbol: str,
        side: str,
        quantity: int,
        target_price: float,
        market_data_func,
        order_submit_func,
        order_cancel_func,
        order_status_func,
        strategy: ExecutionStrategy,
        limit_price: Optional[float]
    ) -> Dict:
        """Execute a single order slice with dynamic pricing"""

        filled_qty = 0
        filled_cost = 0
        attempts = 0
        current_order_id = None

        start_time = time.time()

        while (filled_qty < quantity and
               attempts < self.config.max_attempts and
               (time.time() - start_time) < self.config.max_wait_time):

            attempts += 1

            try:
                # Get fresh market data
                market_depth = self._get_market_depth(symbol, market_data_func)

                # Calculate optimal price for this attempt
                order_price = self._adjust_price_dynamically(
                    market_depth, side, strategy, target_price,
                    limit_price, attempts
                )

                # Cancel existing order if any
                if current_order_id:
                    try:
                        order_cancel_func(current_order_id)
                    except:
                        pass

                # Submit new order
                remaining_qty = quantity - filled_qty
                order_id = order_submit_func(
                    symbol=symbol,
                    side=side,
                    quantity=remaining_qty,
                    order_type='limit',
                    limit_price=order_price
                )

                current_order_id = order_id

                # Wait for fill with periodic checks
                wait_time = 0
                check_interval = self.config.reorder_interval

                while wait_time < self.config.max_wait_time / self.config.max_attempts:
                    time.sleep(check_interval)
                    wait_time += check_interval

                    # Check order status
                    order_info = order_status_func(order_id)

                    if order_info['status'] == 'filled':
                        filled_qty += order_info['filled_qty']
                        filled_cost += order_info['filled_qty'] * order_info['avg_fill_price']
                        current_order_id = None
                        break
                    elif order_info['status'] == 'partially_filled':
                        partial_fill = order_info['filled_qty']
                        if partial_fill > filled_qty:
                            filled_cost += (partial_fill - filled_qty) * order_info['avg_fill_price']
                            filled_qty = partial_fill

                    # Check if we should adjust price
                    if wait_time >= check_interval:
                        break

            except Exception as e:
                logger.warning(f"Slice execution attempt {attempts} failed: {str(e)}")
                continue

        # Cancel any remaining order
        if current_order_id:
            try:
                order_cancel_func(current_order_id)
            except:
                pass

        avg_price = filled_cost / filled_qty if filled_qty > 0 else 0

        return {
            'filled_qty': filled_qty,
            'avg_price': avg_price,
            'attempts': attempts,
            'time': time.time() - start_time
        }

    def _calculate_target_price(
        self,
        market_depth: MarketDepth,
        side: str,
        strategy: ExecutionStrategy,
        limit_price: Optional[float]
    ) -> float:
        """Calculate initial target price based on strategy"""

        if side == "buy":
            base_price = market_depth.bid

            if strategy == ExecutionStrategy.PASSIVE:
                # Join the bid
                target = base_price
            elif strategy == ExecutionStrategy.MODERATE:
                # Slightly above bid
                target = base_price + (self.config.price_improvement_ticks * self.config.tick_size)
            elif strategy == ExecutionStrategy.AGGRESSIVE:
                # Move towards mid price
                target = base_price + (market_depth.spread * 0.4)
            else:  # URGENT
                # Close to ask but with limit protection
                target = market_depth.ask - (self.config.tick_size * 2)

            # Apply limit if specified
            if limit_price:
                target = min(target, limit_price)

        else:  # sell
            base_price = market_depth.ask

            if strategy == ExecutionStrategy.PASSIVE:
                # Join the ask
                target = base_price
            elif strategy == ExecutionStrategy.MODERATE:
                # Slightly below ask
                target = base_price - (self.config.price_improvement_ticks * self.config.tick_size)
            elif strategy == ExecutionStrategy.AGGRESSIVE:
                # Move towards mid price
                target = base_price - (market_depth.spread * 0.4)
            else:  # URGENT
                # Close to bid but with limit protection
                target = market_depth.bid + (self.config.tick_size * 2)

            # Apply limit if specified
            if limit_price:
                target = max(target, limit_price)

        return round(target / self.config.tick_size) * self.config.tick_size

    def _adjust_price_dynamically(
        self,
        market_depth: MarketDepth,
        side: str,
        strategy: ExecutionStrategy,
        original_target: float,
        limit_price: Optional[float],
        attempt: int
    ) -> float:
        """
        Dynamically adjust price based on market conditions and attempt number
        Becomes more aggressive with each attempt
        """

        # Calculate urgency factor (increases with attempts)
        urgency = min(attempt / self.config.max_attempts, 1.0)

        # Consider order book imbalance
        imbalance = market_depth.imbalance

        if side == "buy":
            # Start at bid, move towards ask based on urgency
            if imbalance > 0.3:  # More buyers, be more aggressive
                urgency_adjustment = urgency * 1.2
            else:
                urgency_adjustment = urgency

            price = market_depth.bid + (market_depth.spread * urgency_adjustment * 0.8)

            # Apply limit
            if limit_price:
                price = min(price, limit_price)

        else:  # sell
            # Start at ask, move towards bid based on urgency
            if imbalance < -0.3:  # More sellers, be more aggressive
                urgency_adjustment = urgency * 1.2
            else:
                urgency_adjustment = urgency

            price = market_depth.ask - (market_depth.spread * urgency_adjustment * 0.8)

            # Apply limit
            if limit_price:
                price = max(price, limit_price)

        return round(price / self.config.tick_size) * self.config.tick_size

    def _create_order_slices(self, quantity: int, market_depth: MarketDepth) -> List[int]:
        """Break large orders into optimal slices"""

        if quantity <= self.config.max_order_size:
            return [quantity]

        # Consider liquidity (bid/ask sizes)
        avg_book_size = (market_depth.bid_size + market_depth.ask_size) / 2
        optimal_slice = min(
            self.config.max_order_size,
            max(self.config.min_slice_size, int(avg_book_size * 0.3))
        )

        # Create slices
        slices = []
        remaining = quantity

        while remaining > 0:
            slice_size = min(optimal_slice, remaining)
            slices.append(slice_size)
            remaining -= slice_size

        logger.info(f"Order sliced into {len(slices)} pieces: {slices}")
        return slices

    def _get_market_depth(self, symbol: str, market_data_func) -> MarketDepth:
        """Get current market depth information"""
        data = market_data_func(symbol)

        return MarketDepth(
            bid=data.get('bid', 0),
            ask=data.get('ask', 0),
            bid_size=data.get('bid_size', 0),
            ask_size=data.get('ask_size', 0),
            last_price=data.get('last', 0),
            volume=data.get('volume', 0)
        )

    def _validate_market_conditions(self, market_depth: MarketDepth) -> bool:
        """Validate that market conditions are suitable for execution"""

        # Check spread
        if market_depth.spread_percentage > self.config.max_spread_percentage:
            logger.warning(f"Spread too wide: {market_depth.spread_percentage:.2f}%")
            return False

        # Check for valid prices
        if market_depth.bid <= 0 or market_depth.ask <= 0:
            logger.warning("Invalid bid/ask prices")
            return False

        # Check for crossed market
        if market_depth.bid >= market_depth.ask:
            logger.warning("Crossed market detected")
            return False

        return True

    def _calculate_slippage(self, executed_price: float, target_price: float, side: str) -> float:
        """Calculate slippage (positive = worse than target, negative = better)"""
        if side == "buy":
            return executed_price - target_price
        else:
            return target_price - executed_price

    def get_performance_metrics(self) -> Dict:
        """Calculate execution performance metrics"""

        if not self.execution_history:
            return {}

        successful_executions = [e for e in self.execution_history if e.success]

        return {
            'total_executions': len(self.execution_history),
            'successful_executions': len(successful_executions),
            'success_rate': len(successful_executions) / len(self.execution_history),
            'avg_slippage_pct': np.mean([e.slippage_percentage for e in successful_executions]) if successful_executions else 0,
            'avg_execution_time': np.mean([e.execution_time for e in self.execution_history]),
            'avg_attempts': np.mean([e.attempts for e in self.execution_history]),
            'total_shares': sum(e.filled_quantity for e in successful_executions),
            'price_improvement_rate': len([e for e in successful_executions if e.slippage < 0]) / len(successful_executions) if successful_executions else 0
        }

    def reset_history(self):
        """Clear execution history"""
        self.execution_history.clear()