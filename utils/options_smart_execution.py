"""
Smart Execution Engine for Options Trading
Handles the unique challenges of options execution:
- Wider bid-ask spreads
- Lower liquidity
- Complex pricing (Greeks)
- Multi-leg strategies
- Volatility considerations
"""

import time
import logging
from typing import Dict, List, Optional, Tuple, Literal
from dataclasses import dataclass, field
from datetime import datetime, date
from enum import Enum
import numpy as np

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class OptionType(Enum):
    """Option types"""
    CALL = "call"
    PUT = "put"


class OptionStrategy(Enum):
    """Multi-leg option strategies"""
    SINGLE = "single"
    VERTICAL = "vertical"
    IRON_CONDOR = "iron_condor"
    BUTTERFLY = "butterfly"
    STRADDLE = "straddle"
    STRANGLE = "strangle"
    CALENDAR = "calendar"


class OptionsExecutionStrategy(Enum):
    """Options-specific execution strategies"""
    MID_PRICE = "mid_price"  # Start at mid, most common
    PENNY_WIDE = "penny_wide"  # Mid +/- $0.01
    NICKEL_WIDE = "nickel_wide"  # Mid +/- $0.05
    AGGRESSIVE = "aggressive"  # Move quickly toward ask/bid
    MARKET_MAKER = "market_maker"  # Try to capture spread
    URGENT = "urgent"  # Near market price


@dataclass
class OptionContract:
    """Option contract details"""
    symbol: str  # Underlying symbol
    strike: float
    expiration: date
    option_type: OptionType
    contract_symbol: str  # Full option symbol (OCC format)

    def __str__(self):
        return f"{self.symbol} {self.strike}{self.option_type.value[0].upper()} {self.expiration.strftime('%m/%d')}"


@dataclass
class OptionsMarketData:
    """Options market depth"""
    contract: OptionContract
    bid: float
    ask: float
    bid_size: int
    ask_size: int
    last: float
    volume: int
    open_interest: int
    implied_volatility: float
    delta: Optional[float] = None
    gamma: Optional[float] = None
    theta: Optional[float] = None
    vega: Optional[float] = None
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def spread(self) -> float:
        """Bid-ask spread"""
        return self.ask - self.bid

    @property
    def spread_percentage(self) -> float:
        """Spread as % of mid price"""
        mid = self.mid_price
        return (self.spread / mid * 100) if mid > 0 else 0

    @property
    def mid_price(self) -> float:
        """Mid price"""
        return (self.bid + self.ask) / 2

    @property
    def spread_width(self) -> float:
        """Spread width in ticks (for options, usually $0.05 increments)"""
        return round(self.spread / 0.05)

    @property
    def liquidity_score(self) -> float:
        """Score 0-100 representing liquidity"""
        # Based on volume, OI, and spread
        volume_score = min(self.volume / 100, 1.0) * 40
        oi_score = min(self.open_interest / 1000, 1.0) * 40
        spread_score = max(0, (1 - self.spread_percentage / 10)) * 20
        return volume_score + oi_score + spread_score


@dataclass
class OptionsExecutionConfig:
    """Configuration for options execution"""
    # Pricing
    min_price_increment: float = 0.05  # Options usually trade in $0.05 increments (or $0.01)
    max_spread_percentage: float = 15.0  # Options have wider spreads
    max_spread_dollars: float = 0.50  # Max absolute spread to attempt

    # Timing - options need more patience
    max_wait_time: float = 10.0  # Longer wait for illiquid options
    reorder_interval: float = 1.0  # Check every second
    slice_interval: float = 2.0  # More time between slices

    # Order sizing
    max_contracts_per_order: int = 10  # Limit order size for liquidity
    min_contracts: int = 1

    # Strategy defaults
    default_strategy: OptionsExecutionStrategy = OptionsExecutionStrategy.MID_PRICE

    # Safety
    max_slippage_percentage: float = 5.0  # Options can have more slippage
    max_attempts: int = 8

    # Liquidity filters
    min_open_interest: int = 50  # Minimum OI to trade
    min_volume: int = 10  # Minimum daily volume

    # Greeks-based adjustments
    use_delta_adjustment: bool = True  # Adjust urgency based on delta
    high_gamma_caution: bool = True  # Be more careful with high gamma


@dataclass
class OptionsExecutionResult:
    """Result of options execution"""
    success: bool
    contracts_filled: int
    average_price: float
    target_price: float
    slippage: float
    slippage_percentage: float
    execution_time: float
    attempts: int
    contract: OptionContract
    status: str
    message: str
    fills: List[Dict] = field(default_factory=list)
    final_spread: float = 0
    liquidity_score: float = 0


class OptionsSmartExecutionEngine:
    """
    Smart execution engine optimized for options trading
    """

    def __init__(self, config: Optional[OptionsExecutionConfig] = None):
        self.config = config or OptionsExecutionConfig()
        self.execution_history: List[OptionsExecutionResult] = []
        self.active_orders: Dict[str, Dict] = {}

    def execute_option_order(
        self,
        contract: OptionContract,
        side: Literal["buy", "sell", "buy_to_open", "sell_to_open", "buy_to_close", "sell_to_close"],
        quantity: int,
        market_data_func,
        order_submit_func,
        order_cancel_func,
        order_status_func,
        strategy: Optional[OptionsExecutionStrategy] = None,
        limit_price: Optional[float] = None,
        urgency: float = 0.5  # 0 = patient, 1 = urgent
    ) -> OptionsExecutionResult:
        """
        Execute options order with smart pricing

        Args:
            contract: Option contract details
            side: Order side (buy_to_open, sell_to_close, etc.)
            quantity: Number of contracts
            market_data_func: Function to get market data
            order_submit_func: Function to submit orders
            order_cancel_func: Function to cancel orders
            order_status_func: Function to check order status
            strategy: Execution strategy
            limit_price: Hard limit price
            urgency: Urgency factor 0-1
        """

        strategy = strategy or self.config.default_strategy
        start_time = time.time()

        logger.info(f"📋 Options Execution: {side.upper()} {quantity} {contract}")
        logger.info(f"   Strategy: {strategy.value}, Urgency: {urgency:.1f}")

        try:
            # Get market data
            market_data = self._get_options_market_data(contract, market_data_func)

            # Validate tradability
            if not self._validate_option_tradability(market_data):
                return self._create_failed_result(contract, quantity, 0,
                    "Option fails tradability checks", start_time)

            # Log market conditions
            logger.info(f"   Market: ${market_data.bid:.2f} x ${market_data.ask:.2f} "
                       f"(Spread: ${market_data.spread:.2f} / {market_data.spread_percentage:.1f}%)")
            logger.info(f"   Volume: {market_data.volume}, OI: {market_data.open_interest}, "
                       f"IV: {market_data.implied_volatility:.1%}")

            # Determine if buying or selling
            is_buy = side in ["buy", "buy_to_open", "buy_to_close"]

            # Calculate target price
            target_price = self._calculate_options_target_price(
                market_data, is_buy, strategy, limit_price, urgency
            )

            logger.info(f"   Target Price: ${target_price:.2f}")

            # Execute with smart order management
            fills = []
            total_filled = 0
            total_cost = 0
            attempts = 0

            # Slice orders if needed
            order_slices = self._create_options_order_slices(quantity, market_data)

            for slice_qty in order_slices:
                if total_filled >= quantity:
                    break

                slice_result = self._execute_options_slice(
                    contract=contract,
                    side=side,
                    quantity=slice_qty,
                    target_price=target_price,
                    market_data_func=market_data_func,
                    order_submit_func=order_submit_func,
                    order_cancel_func=order_cancel_func,
                    order_status_func=order_status_func,
                    strategy=strategy,
                    is_buy=is_buy,
                    limit_price=limit_price,
                    urgency=urgency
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
            slippage = self._calculate_slippage(avg_price, target_price, is_buy)
            slippage_pct = (abs(slippage) / target_price * 100) if target_price > 0 else 0

            success = total_filled >= quantity

            result = OptionsExecutionResult(
                success=success,
                contracts_filled=total_filled,
                average_price=avg_price,
                target_price=target_price,
                slippage=slippage,
                slippage_percentage=slippage_pct,
                execution_time=time.time() - start_time,
                attempts=attempts,
                contract=contract,
                status="filled" if success else ("partial" if total_filled > 0 else "failed"),
                message=f"Filled {total_filled}/{quantity} contracts @ ${avg_price:.2f}",
                fills=fills,
                final_spread=market_data.spread,
                liquidity_score=market_data.liquidity_score
            )

            self.execution_history.append(result)

            # Log result
            status_emoji = "✅" if success else "⚠️"
            improvement_emoji = "🎯" if slippage < 0 else ""

            logger.info(f"{status_emoji} Execution Complete: {total_filled}/{quantity} @ ${avg_price:.2f}")
            logger.info(f"   Slippage: ${slippage:.3f} ({slippage_pct:.2f}%) {improvement_emoji}")
            logger.info(f"   Time: {result.execution_time:.2f}s, Attempts: {attempts}")

            return result

        except Exception as e:
            logger.error(f"❌ Execution error: {str(e)}")
            return self._create_failed_result(contract, quantity, 0,
                f"Error: {str(e)}", start_time)

    def execute_multi_leg_strategy(
        self,
        legs: List[Dict],  # List of {contract, side, quantity}
        market_data_func,
        order_submit_func,
        order_cancel_func,
        order_status_func,
        strategy: Optional[OptionsExecutionStrategy] = None,
        max_net_price: Optional[float] = None  # For spreads
    ) -> Dict:
        """
        Execute multi-leg option strategy (spreads, condors, etc.)

        Args:
            legs: List of dicts with contract, side, quantity
            max_net_price: Maximum net debit (or minimum credit if negative)
        """

        logger.info(f"\n🔗 Multi-Leg Execution: {len(legs)} legs")

        start_time = time.time()
        results = []

        # Try to execute as a single multi-leg order first (if broker supports)
        try:
            multi_leg_result = self._try_multi_leg_order(
                legs, market_data_func, order_submit_func,
                order_cancel_func, order_status_func, strategy, max_net_price
            )

            if multi_leg_result['success']:
                logger.info("✅ Multi-leg order filled as single transaction")
                return multi_leg_result

        except Exception as e:
            logger.warning(f"Multi-leg order failed, executing legs individually: {e}")

        # Execute legs individually if multi-leg order fails
        logger.info("Executing legs individually...")

        for i, leg in enumerate(legs, 1):
            logger.info(f"\n--- Leg {i}/{len(legs)} ---")

            result = self.execute_option_order(
                contract=leg['contract'],
                side=leg['side'],
                quantity=leg['quantity'],
                market_data_func=market_data_func,
                order_submit_func=order_submit_func,
                order_cancel_func=order_cancel_func,
                order_status_func=order_status_func,
                strategy=strategy,
                urgency=0.7  # Moderate urgency for spreads
            )

            results.append(result)

            # If any leg fails critically, consider stopping
            if not result.success and leg.get('required', True):
                logger.error(f"❌ Required leg {i} failed, aborting strategy")
                break

            # Brief pause between legs
            time.sleep(0.5)

        # Calculate net results
        net_price = sum(
            r.average_price * (1 if 'buy' in legs[i]['side'] else -1) * r.contracts_filled
            for i, r in enumerate(results)
        ) / max(1, sum(r.contracts_filled for r in results))

        all_success = all(r.success for r in results)

        return {
            'success': all_success,
            'legs': results,
            'net_price': net_price,
            'execution_time': time.time() - start_time,
            'message': f"Multi-leg: {'Complete' if all_success else 'Partial'}"
        }

    def _execute_options_slice(
        self,
        contract: OptionContract,
        side: str,
        quantity: int,
        target_price: float,
        market_data_func,
        order_submit_func,
        order_cancel_func,
        order_status_func,
        strategy: OptionsExecutionStrategy,
        is_buy: bool,
        limit_price: Optional[float],
        urgency: float
    ) -> Dict:
        """Execute a single slice with options-specific logic"""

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
                # Fresh market data
                market_data = self._get_options_market_data(contract, market_data_func)

                # Calculate price for this attempt
                order_price = self._adjust_options_price_dynamically(
                    market_data, is_buy, strategy, target_price,
                    limit_price, attempts, urgency
                )

                # Round to valid increment
                order_price = self._round_to_tick(order_price)

                logger.debug(f"Attempt {attempts}: Placing order @ ${order_price:.2f}")

                # Cancel existing order
                if current_order_id:
                    try:
                        order_cancel_func(current_order_id)
                    except:
                        pass

                # Submit order
                remaining_qty = quantity - filled_qty
                order_id = order_submit_func(
                    contract_symbol=contract.contract_symbol,
                    side=side,
                    quantity=remaining_qty,
                    order_type='limit',
                    limit_price=order_price
                )

                current_order_id = order_id

                # Wait and check status
                wait_time = 0
                check_interval = self.config.reorder_interval

                while wait_time < (self.config.max_wait_time / self.config.max_attempts):
                    time.sleep(check_interval)
                    wait_time += check_interval

                    order_info = order_status_func(order_id)

                    if order_info['status'] == 'filled':
                        filled_qty += order_info['filled_qty']
                        filled_cost += order_info['filled_qty'] * order_info['avg_fill_price']
                        current_order_id = None
                        break
                    elif order_info['status'] == 'partially_filled':
                        partial = order_info['filled_qty']
                        if partial > filled_qty:
                            filled_cost += (partial - filled_qty) * order_info['avg_fill_price']
                            filled_qty = partial

                    if wait_time >= check_interval:
                        break

            except Exception as e:
                logger.warning(f"Slice attempt {attempts} error: {e}")
                continue

        # Cleanup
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

    def _calculate_options_target_price(
        self,
        market_data: OptionsMarketData,
        is_buy: bool,
        strategy: OptionsExecutionStrategy,
        limit_price: Optional[float],
        urgency: float
    ) -> float:
        """Calculate target price for options based on strategy"""

        mid = market_data.mid_price
        spread = market_data.spread

        if strategy == OptionsExecutionStrategy.MID_PRICE:
            # Start at mid price
            target = mid

        elif strategy == OptionsExecutionStrategy.PENNY_WIDE:
            # Mid +/- $0.01
            target = mid + (0.01 if is_buy else -0.01)

        elif strategy == OptionsExecutionStrategy.NICKEL_WIDE:
            # Mid +/- $0.05
            target = mid + (0.05 if is_buy else -0.05)

        elif strategy == OptionsExecutionStrategy.AGGRESSIVE:
            # Move 40% toward ask/bid
            if is_buy:
                target = mid + (spread * 0.4)
            else:
                target = mid - (spread * 0.4)

        elif strategy == OptionsExecutionStrategy.MARKET_MAKER:
            # Try to get filled at better than mid
            if is_buy:
                target = market_data.bid + 0.05
            else:
                target = market_data.ask - 0.05

        else:  # URGENT
            # Close to market price
            if is_buy:
                target = market_data.ask - 0.05
            else:
                target = market_data.bid + 0.05

        # Apply urgency adjustment
        if is_buy:
            target = mid + ((target - mid) * (0.5 + urgency * 0.5))
        else:
            target = mid + ((target - mid) * (0.5 + urgency * 0.5))

        # Apply limit price
        if limit_price:
            if is_buy:
                target = min(target, limit_price)
            else:
                target = max(target, limit_price)

        return self._round_to_tick(target)

    def _adjust_options_price_dynamically(
        self,
        market_data: OptionsMarketData,
        is_buy: bool,
        strategy: OptionsExecutionStrategy,
        original_target: float,
        limit_price: Optional[float],
        attempt: int,
        urgency: float
    ) -> float:
        """Dynamically adjust price based on attempts and market conditions"""

        # Increase aggression with attempts
        attempt_factor = min(attempt / self.config.max_attempts, 1.0)
        urgency_factor = urgency + (attempt_factor * 0.3)
        urgency_factor = min(urgency_factor, 1.0)

        mid = market_data.mid_price
        spread = market_data.spread

        # Consider liquidity - be more aggressive with low liquidity
        liquidity_adjustment = 1.0
        if market_data.liquidity_score < 30:
            liquidity_adjustment = 1.2
        elif market_data.liquidity_score < 50:
            liquidity_adjustment = 1.1

        # Walk toward the market
        if is_buy:
            # Start at bid, move toward ask
            price = market_data.bid + (spread * urgency_factor * 0.9 * liquidity_adjustment)

            # Don't cross ask unless desperate
            price = min(price, market_data.ask - 0.01)

            if limit_price:
                price = min(price, limit_price)
        else:
            # Start at ask, move toward bid
            price = market_data.ask - (spread * urgency_factor * 0.9 * liquidity_adjustment)

            # Don't cross bid unless desperate
            price = max(price, market_data.bid + 0.01)

            if limit_price:
                price = max(price, limit_price)

        return self._round_to_tick(price)

    def _create_options_order_slices(self, quantity: int, market_data: OptionsMarketData) -> List[int]:
        """Slice options orders based on liquidity"""

        if quantity <= self.config.max_contracts_per_order:
            return [quantity]

        # Consider available liquidity
        avg_size = (market_data.bid_size + market_data.ask_size) / 2

        # For low liquidity, slice smaller
        if market_data.liquidity_score < 40:
            slice_size = min(5, self.config.max_contracts_per_order)
        elif avg_size < 20:
            slice_size = min(10, self.config.max_contracts_per_order)
        else:
            slice_size = self.config.max_contracts_per_order

        slices = []
        remaining = quantity

        while remaining > 0:
            current_slice = min(slice_size, remaining)
            slices.append(current_slice)
            remaining -= current_slice

        if len(slices) > 1:
            logger.info(f"Order sliced into {len(slices)} pieces: {slices}")

        return slices

    def _get_options_market_data(self, contract: OptionContract, market_data_func) -> OptionsMarketData:
        """Get market data for option contract"""
        data = market_data_func(contract.contract_symbol)

        return OptionsMarketData(
            contract=contract,
            bid=data.get('bid', 0),
            ask=data.get('ask', 0),
            bid_size=data.get('bid_size', 0),
            ask_size=data.get('ask_size', 0),
            last=data.get('last', 0),
            volume=data.get('volume', 0),
            open_interest=data.get('open_interest', 0),
            implied_volatility=data.get('implied_volatility', 0),
            delta=data.get('delta'),
            gamma=data.get('gamma'),
            theta=data.get('theta'),
            vega=data.get('vega')
        )

    def _validate_option_tradability(self, market_data: OptionsMarketData) -> bool:
        """Validate that option is tradable"""

        # Check for valid prices
        if market_data.bid <= 0 or market_data.ask <= 0:
            logger.warning("Invalid bid/ask prices")
            return False

        # Check for crossed market
        if market_data.bid >= market_data.ask:
            logger.warning("Crossed market")
            return False

        # Check spread
        if market_data.spread > self.config.max_spread_dollars:
            logger.warning(f"Spread too wide: ${market_data.spread:.2f}")
            return False

        if market_data.spread_percentage > self.config.max_spread_percentage:
            logger.warning(f"Spread too wide: {market_data.spread_percentage:.1f}%")
            return False

        # Check liquidity
        if market_data.open_interest < self.config.min_open_interest:
            logger.warning(f"Low open interest: {market_data.open_interest}")
            return False

        return True

    def _try_multi_leg_order(
        self,
        legs: List[Dict],
        market_data_func,
        order_submit_func,
        order_cancel_func,
        order_status_func,
        strategy: Optional[OptionsExecutionStrategy],
        max_net_price: Optional[float]
    ) -> Dict:
        """Attempt to execute multi-leg order as single transaction"""

        # This would use broker-specific multi-leg order API
        # Many brokers support spread orders (vertical, iron condor, etc.)

        # Placeholder for broker implementation
        raise NotImplementedError("Multi-leg orders require broker-specific implementation")

    def _round_to_tick(self, price: float) -> float:
        """Round price to valid tick size"""
        # Options < $3 trade in $0.05, >= $3 trade in $0.05 or $0.01 depending on broker
        if price < 3.0:
            return round(price / 0.05) * 0.05
        else:
            return round(price / self.config.min_price_increment) * self.config.min_price_increment

    def _calculate_slippage(self, executed_price: float, target_price: float, is_buy: bool) -> float:
        """Calculate slippage"""
        if is_buy:
            return executed_price - target_price
        else:
            return target_price - executed_price

    def _create_failed_result(
        self,
        contract: OptionContract,
        quantity: int,
        attempts: int,
        message: str,
        start_time: float
    ) -> OptionsExecutionResult:
        """Create a failed execution result"""
        return OptionsExecutionResult(
            success=False,
            contracts_filled=0,
            average_price=0,
            target_price=0,
            slippage=0,
            slippage_percentage=0,
            execution_time=time.time() - start_time,
            attempts=attempts,
            contract=contract,
            status="failed",
            message=message
        )

    def get_performance_metrics(self) -> Dict:
        """Get execution performance metrics"""

        if not self.execution_history:
            return {}

        successful = [e for e in self.execution_history if e.success]

        return {
            'total_executions': len(self.execution_history),
            'successful_executions': len(successful),
            'success_rate': len(successful) / len(self.execution_history),
            'avg_slippage_pct': np.mean([e.slippage_percentage for e in successful]) if successful else 0,
            'avg_execution_time': np.mean([e.execution_time for e in self.execution_history]),
            'avg_attempts': np.mean([e.attempts for e in self.execution_history]),
            'total_contracts': sum(e.contracts_filled for e in successful),
            'price_improvement_rate': len([e for e in successful if e.slippage < 0]) / len(successful) if successful else 0,
            'avg_liquidity_score': np.mean([e.liquidity_score for e in successful]) if successful else 0
        }