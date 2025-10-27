"""
Test Options Smart Execution Engine
"""

import time
import logging
from datetime import date, datetime, timedelta
from typing import Dict
from utils.options_smart_execution import (
    OptionsSmartExecutionEngine,
    OptionsExecutionConfig,
    OptionsExecutionStrategy,
    OptionContract,
    OptionType
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class OptionsPaperTradingSimulator:
    """Simulates options trading for testing"""

    def __init__(self, api_client):
        self.api = api_client
        self.orders = {}
        self.order_counter = 0

    def get_option_market_data(self, contract_symbol: str) -> Dict:
        """Get real-time options market data"""
        try:
            # For Alpaca or other brokers with options support
            quote = self.api.get_option_quote(contract_symbol)

            return {
                'bid': float(quote.bid_price or 0),
                'ask': float(quote.ask_price or 0),
                'bid_size': int(quote.bid_size or 0),
                'ask_size': int(quote.ask_size or 0),
                'last': float(quote.last_price or 0),
                'volume': int(quote.volume or 0),
                'open_interest': int(quote.open_interest or 0),
                'implied_volatility': float(quote.implied_volatility or 0.3),
                'delta': float(quote.delta or 0) if hasattr(quote, 'delta') else None,
                'gamma': float(quote.gamma or 0) if hasattr(quote, 'gamma') else None,
                'theta': float(quote.theta or 0) if hasattr(quote, 'theta') else None,
                'vega': float(quote.vega or 0) if hasattr(quote, 'vega') else None
            }

        except Exception as e:
            logger.error(f"Error fetching option data: {e}")
            # Return mock data for testing
            return self._generate_mock_option_data()

    def _generate_mock_option_data(self) -> Dict:
        """Generate realistic mock option data for testing"""
        import random

        mid_price = random.uniform(1.0, 5.0)
        spread = random.uniform(0.05, 0.20)

        return {
            'bid': mid_price - spread/2,
            'ask': mid_price + spread/2,
            'bid_size': random.randint(10, 100),
            'ask_size': random.randint(10, 100),
            'last': mid_price,
            'volume': random.randint(50, 500),
            'open_interest': random.randint(100, 5000),
            'implied_volatility': random.uniform(0.2, 0.6),
            'delta': random.uniform(-0.5, 0.5),
            'gamma': random.uniform(0.01, 0.05),
            'theta': random.uniform(-0.05, -0.01),
            'vega': random.uniform(0.05, 0.15)
        }

    def submit_option_order(self, contract_symbol: str, side: str,
                           quantity: int, order_type: str, limit_price: float) -> str:
        """Submit simulated options order"""
        self.order_counter += 1
        order_id = f"OPT_{self.order_counter}_{int(time.time() * 1000)}"

        self.orders[order_id] = {
            'id': order_id,
            'contract_symbol': contract_symbol,
            'side': side,
            'quantity': quantity,
            'order_type': order_type,
            'limit_price': limit_price,
            'status': 'new',
            'filled_qty': 0,
            'avg_fill_price': 0,
            'submitted_at': datetime.now()
        }

        logger.debug(f"Option order submitted: {order_id} - {side} {quantity} @ ${limit_price:.2f}")
        return order_id

    def cancel_option_order(self, order_id: str) -> bool:
        """Cancel options order"""
        if order_id in self.orders:
            self.orders[order_id]['status'] = 'cancelled'
            logger.debug(f"Option order cancelled: {order_id}")
            return True
        return False

    def get_option_order_status(self, order_id: str) -> Dict:
        """Check option order status and simulate fill"""
        if order_id not in self.orders:
            raise ValueError(f"Order {order_id} not found")

        order = self.orders[order_id]

        if order['status'] in ['filled', 'cancelled']:
            return {
                'status': order['status'],
                'filled_qty': order['filled_qty'],
                'avg_fill_price': order['avg_fill_price']
            }

        # Simulate fill - options are slower to fill
        market = self.get_option_market_data(order['contract_symbol'])
        filled = self._simulate_option_fill(order, market)

        if filled:
            if order['filled_qty'] >= order['quantity']:
                order['status'] = 'filled'
            elif order['filled_qty'] > 0:
                order['status'] = 'partially_filled'

        return {
            'status': order['status'],
            'filled_qty': order['filled_qty'],
            'avg_fill_price': order['avg_fill_price']
        }

    def _simulate_option_fill(self, order: Dict, market: Dict) -> bool:
        """Simulate option fill logic"""
        import numpy as np

        remaining_qty = order['quantity'] - order['filled_qty']

        if remaining_qty <= 0:
            return False

        side = order['side']
        limit_price = order['limit_price']

        fill_qty = 0
        fill_price = 0

        # Determine if buying or selling
        is_buy = 'buy' in side.lower()

        if is_buy:
            if limit_price >= market['ask']:
                # Aggressive buy - likely to fill
                fill_qty = min(remaining_qty, max(1, market['ask_size'] // 2))
                fill_price = market['ask']
            elif limit_price >= market['bid'] + 0.05:
                # Mid price or better - 40% chance
                if np.random.random() < 0.40:
                    fill_qty = min(remaining_qty, np.random.randint(1, 5))
                    fill_price = limit_price
        else:
            if limit_price <= market['bid']:
                # Aggressive sell - likely to fill
                fill_qty = min(remaining_qty, max(1, market['bid_size'] // 2))
                fill_price = market['bid']
            elif limit_price <= market['ask'] - 0.05:
                # Mid price or better - 40% chance
                if np.random.random() < 0.40:
                    fill_qty = min(remaining_qty, np.random.randint(1, 5))
                    fill_price = limit_price

        if fill_qty > 0:
            old_filled = order['filled_qty']
            order['filled_qty'] += fill_qty

            if old_filled == 0:
                order['avg_fill_price'] = fill_price
            else:
                total_cost = (old_filled * order['avg_fill_price']) + (fill_qty * fill_price)
                order['avg_fill_price'] = total_cost / order['filled_qty']

            logger.debug(f"Option fill: {fill_qty} contracts @ ${fill_price:.2f}")
            return True

        return False


def test_single_option_execution():
    """Test single option execution"""

    print("\n" + "="*70)
    print("OPTIONS SMART EXECUTION ENGINE - TEST")
    print("="*70 + "\n")

    # Setup (replace with your actual broker client)
    try:
        # Example: Initialize your broker API
        # from alpaca.trading.client import TradingClient
        # api_client = TradingClient(API_KEY, API_SECRET, paper=True)

        # For testing without real API:
        api_client = None  # Mock client

    except Exception as e:
        print(f"⚠️  Using mock data for testing: {e}")
        api_client = None

    simulator = OptionsPaperTradingSimulator(api_client)

    # Configure for options
    config = OptionsExecutionConfig(
        min_price_increment=0.05,
        max_spread_percentage=20.0,
        max_spread_dollars=0.50,
        max_wait_time=8.0,
        reorder_interval=1.0,
        max_contracts_per_order=10,
        max_attempts=6,
        default_strategy=OptionsExecutionStrategy.MID_PRICE
    )

    engine = OptionsSmartExecutionEngine(config)

    # Create test contract
    expiration = date.today() + timedelta(days=30)
    contract = OptionContract(
        symbol="AAPL",
        strike=185.0,
        expiration=expiration,
        option_type=OptionType.CALL,
        contract_symbol=f"AAPL{expiration.strftime('%y%m%d')}C00185000"
    )

    print(f"Testing with: {contract}\n")

    # Test 1: Buy to open with MID_PRICE strategy
    print("-" * 70)
    print("TEST 1: BUY TO OPEN - MID_PRICE STRATEGY")
    print("-" * 70)

    result = engine.execute_option_order(
        contract=contract,
        side="buy_to_open",
        quantity=5,
        market_data_func=simulator.get_option_market_data,
        order_submit_func=simulator.submit_option_order,
        order_cancel_func=simulator.cancel_option_order,
        order_status_func=simulator.get_option_order_status,
        strategy=OptionsExecutionStrategy.MID_PRICE,
        urgency=0.5
    )

    print(f"\n📊 RESULT:")
    print(f"  Status: {result.status}")
    print(f"  Filled: {result.contracts_filled}/5 contracts")
    print(f"  Avg Price: ${result.average_price:.2f}")
    print(f"  Target: ${result.target_price:.2f}")
    print(f"  Slippage: ${result.slippage:.3f} ({result.slippage_percentage:.2f}%)")
    print(f"  Time: {result.execution_time:.2f}s")
    print(f"  Attempts: {result.attempts}")
    print(f"  Liquidity Score: {result.liquidity_score:.1f}/100")

    if result.slippage < 0:
        print(f"  🎯 PRICE IMPROVEMENT!")

    time.sleep(2)

    # Test 2: Sell to close with AGGRESSIVE strategy
    print("\n" + "-" * 70)
    print("TEST 2: SELL TO CLOSE - AGGRESSIVE STRATEGY")
    print("-" * 70)

    result2 = engine.execute_option_order(
        contract=contract,
        side="sell_to_close",
        quantity=5,
        market_data_func=simulator.get_option_market_data,
        order_submit_func=simulator.submit_option_order,
        order_cancel_func=simulator.cancel_option_order,
        order_status_func=simulator.get_option_order_status,
        strategy=OptionsExecutionStrategy.AGGRESSIVE,
        urgency=0.8
    )

    print(f"\n📊 RESULT:")
    print(f"  Status: {result2.status}")
    print(f"  Filled: {result2.contracts_filled}/5 contracts")
    print(f"  Avg Price: ${result2.average_price:.2f}")
    print(f"  Slippage: ${result2.slippage:.3f} ({result2.slippage_percentage:.2f}%)")
    print(f"  Time: {result2.execution_time:.2f}s")

    # Performance summary
    print("\n" + "="*70)
    print("PERFORMANCE SUMMARY")
    print("="*70)

    metrics = engine.get_performance_metrics()
    print(f"\nTotal Executions: {metrics['total_executions']}")
    print(f"Success Rate: {metrics['success_rate']:.1%}")
    print(f"Avg Slippage: {metrics['avg_slippage_pct']:.2f}%")
    print(f"Avg Execution Time: {metrics['avg_execution_time']:.2f}s")
    print(f"Price Improvement Rate: {metrics['price_improvement_rate']:.1%}")
    print(f"Total Contracts: {metrics['total_contracts']}")
    print(f"Avg Liquidity Score: {metrics['avg_liquidity_score']:.1f}/100")

    print("\n✅ Options execution test complete!\n")


def test_vertical_spread():
    """Test vertical spread execution"""

    print("\n" + "="*70)
    print("VERTICAL SPREAD EXECUTION TEST")
    print("="*70 + "\n")

    api_client = None
    simulator = OptionsPaperTradingSimulator(api_client)

    config = OptionsExecutionConfig()
    engine = OptionsSmartExecutionEngine(config)

    expiration = date.today() + timedelta(days=30)

    # Bull call spread: Buy 185 call, Sell 190 call
    long_call = OptionContract(
        symbol="AAPL",
        strike=185.0,
        expiration=expiration,
        option_type=OptionType.CALL,
        contract_symbol=f"AAPL{expiration.strftime('%y%m%d')}C00185000"
    )

    short_call = OptionContract(
        symbol="AAPL",
        strike=190.0,
        expiration=expiration,
        option_type=OptionType.CALL,
        contract_symbol=f"AAPL{expiration.strftime('%y%m%d')}C00190000"
    )

    legs = [
        {'contract': long_call, 'side': 'buy_to_open', 'quantity': 3, 'required': True},
        {'contract': short_call, 'side': 'sell_to_open', 'quantity': 3, 'required': True}
    ]

    print("Executing Bull Call Spread:")
    print(f"  Long:  {long_call}")
    print(f"  Short: {short_call}\n")

    result = engine.execute_multi_leg_strategy(
        legs=legs,
        market_data_func=simulator.get_option_market_data,
        order_submit_func=simulator.submit_option_order,
        order_cancel_func=simulator.cancel_option_order,
        order_status_func=simulator.get_option_order_status,
        strategy=OptionsExecutionStrategy.MID_PRICE,
        max_net_price=2.00  # Max $2.00 debit
    )

    print(f"\n📊 SPREAD RESULT:")
    print(f"  Success: {result['success']}")
    print(f"  Net Price: ${result['net_price']:.2f}")
    print(f"  Execution Time: {result['execution_time']:.2f}s")
    print(f"  Message: {result['message']}")

    for i, leg_result in enumerate(result['legs'], 1):
        print(f"\n  Leg {i}: {leg_result.status}")
        print(f"    Filled: {leg_result.contracts_filled} @ ${leg_result.average_price:.2f}")

    print("\n✅ Spread execution test complete!\n")


if __name__ == "__main__":
    print("\n🚀 Starting Options Smart Execution Tests\n")

    # Test single option
    test_single_option_execution()

    # Test spread
    test_vertical_spread()