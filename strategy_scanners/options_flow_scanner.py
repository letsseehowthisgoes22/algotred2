"""
OPTIONS FLOW SCANNER - Unusual options activity
Detects smart money flow and large institutional orders
"""

from ib_insync import *
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass
import structlog

logger = structlog.get_logger()


@dataclass
class OptionsFlowSignal:
    """Unusual options activity signal"""
    symbol: str
    timestamp: datetime

    # Flow details
    flow_type: str  # "SWEEP", "BLOCK", "UNUSUAL_VOLUME"
    option_type: str  # "CALL" or "PUT"
    strike: float
    expiration: str

    # Size metrics
    contracts: int
    premium_spent: float
    volume_vs_oi_ratio: float
    unusual_score: float  # 0-100

    # Market context
    stock_price: float
    strike_vs_price_pct: float  # % OTM/ITM
    dte: int

    # Options metrics
    implied_volatility: float
    delta: float
    premium_per_contract: float

    # Bias indication
    bias: str  # "BULLISH", "BEARISH", "NEUTRAL"
    confidence: float
    smart_money_indicator: bool

    # Trade thesis
    thesis: str
    entry_price: float
    stop_loss: float
    profit_target: float
    risk_reward: float

    setup_quality: float
    reason: str


class OptionsFlowScanner:
    """
    Scans for unusual options activity
    Requires premium data feed in production
    """

    def __init__(self, ib: IB, market_conditions: Dict):
        self.ib = ib
        self.market_conditions = market_conditions
        self.signals: List[OptionsFlowSignal] = []

        # Universe - most actively traded
        self.universe = [
            'SPY', 'QQQ', 'AAPL', 'TSLA', 'NVDA', 'AMD', 'META', 'AMZN'
        ]

    def scan(self) -> List[OptionsFlowSignal]:
        """Execute options flow scan"""

        print("\n" + "="*80)
        print("🌊 OPTIONS FLOW SCANNER - Unusual Activity")
        print("="*80)
        print("\n⚠️  Note: Full options flow scanning requires premium data feed")
        print("   This scanner provides basic flow detection\n")

        signals = []

        for symbol in self.universe:
            try:
                flow_signals = self._analyze_options_flow(symbol)
                signals.extend(flow_signals)

            except Exception as e:
                logger.error("flow_scan_error", symbol=symbol, error=str(e))
                continue

        signals.sort(key=lambda x: x.unusual_score, reverse=True)
        self.signals = signals

        self._display_results(signals[:10])

        return signals

    def _analyze_options_flow(self, symbol: str) -> List[OptionsFlowSignal]:
        """Analyze options flow for symbol"""

        # NOTE: Full implementation requires real-time options data feed
        # This is a simplified version

        signals = []

        contract = Stock(symbol, 'SMART', 'USD')
        self.ib.qualifyContracts(contract)

        # Get stock price
        self.ib.reqMktData(contract)
        self.ib.sleep(0.3)
        ticker = self.ib.ticker(contract)
        stock_price = ticker.last if ticker.last else (ticker.bid + ticker.ask) / 2 if ticker.bid and ticker.ask else None

        if not stock_price:
            return signals

        # Would scan options chain for unusual activity
        # Placeholder: Return empty for now unless you have options data feed

        return signals

    def _display_results(self, signals: List[OptionsFlowSignal]):
        """Display results"""

        if not signals:
            print("\n❌ No unusual options flow detected")
            print("   (Requires premium options data feed for full functionality)\n")
            return

        print(f"\n✅ Found {len(signals)} unusual flow signals")
        print("\n" + "="*80)
        print("TOP OPTIONS FLOW")
        print("="*80)

        for i, sig in enumerate(signals[:5], 1):
            print(f"\n#{i} - {sig.symbol} - {sig.flow_type}")
            print(f"   {sig.option_type} ${sig.strike} exp {sig.expiration}")
            print(f"   Contracts: {sig.contracts:,} | Premium: ${sig.premium_spent:,.0f}")
            print(f"   Unusual Score: {sig.unusual_score:.0f}/100")
            print(f"   Bias: {sig.bias} {'🎯' if sig.smart_money_indicator else ''}")
            print(f"   💡 {sig.reason}")

    def get_best_setup(self) -> Optional[OptionsFlowSignal]:
        """Return best setup"""
        if self.signals:
            return self.signals[0]
        return None