"""
MOMENTUM SCANNER - First hour breakout opportunities
Detects explosive momentum with volume confirmation
Optimized for market open (9:30-10:30 AM)
"""

from ib_insync import *
import pandas as pd
import numpy as np
from datetime import datetime, time
from typing import Dict, List, Optional
from dataclasses import dataclass
import structlog

logger = structlog.get_logger()


@dataclass
class MomentumSignal:
    """Momentum breakout signal"""
    symbol: str
    direction: str  # "BULLISH" or "BEARISH"
    current_price: float
    price_change_pct: float

    # Momentum metrics
    consecutive_green_bars: int
    consecutive_red_bars: int
    volume_surge: float  # Multiple of average
    momentum_score: float  # 0-100

    # Technical levels
    vwap: float
    premarket_high: float
    premarket_low: float
    opening_range_high: float
    opening_range_low: float

    # Entry parameters
    entry_price: float
    stop_loss: float
    profit_target_1: float
    profit_target_2: float
    risk_reward: float

    # Scoring
    setup_quality: float
    confidence: float

    # Context
    relative_volume: float
    spread_pct: float
    liquidity_score: float

    reason: str
    alerts: List[str]


class MomentumScanner:
    """
    Scans for explosive first-hour momentum
    Best used 9:30 AM - 10:30 AM ET
    """

    def __init__(self, ib: IB, market_conditions: Dict):
        self.ib = ib
        self.market_conditions = market_conditions
        self.signals: List[MomentumSignal] = []

        # High-liquidity universe
        self.universe = [
            'SPY', 'QQQ', 'IWM', 'DIA',
            'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'TSLA', 'META',
            'AMD', 'NFLX', 'BABA', 'DIS', 'BA', 'GS', 'JPM'
        ]

    def scan(self) -> List[MomentumSignal]:
        """Execute momentum scan"""

        print("\n" + "="*80)
        print("🚀 MOMENTUM SCANNER - First Hour Breakouts")
        print("="*80)

        signals = []

        for symbol in self.universe:
            try:
                signal = self._analyze_momentum(symbol)
                if signal and signal.setup_quality >= 70:
                    signals.append(signal)

            except Exception as e:
                logger.error("momentum_scan_error", symbol=symbol, error=str(e))
                continue

        signals.sort(key=lambda x: x.momentum_score, reverse=True)
        self.signals = signals

        self._display_results(signals[:10])

        return signals

    def _analyze_momentum(self, symbol: str) -> Optional[MomentumSignal]:
        """Analyze momentum for single symbol"""

        contract = Stock(symbol, 'SMART', 'USD')
        self.ib.qualifyContracts(contract)

        # Get intraday 5-min bars
        bars = self.ib.reqHistoricalData(
            contract,
            endDateTime='',
            durationStr='1 D',
            barSizeSetting='5 mins',
            whatToShow='TRADES',
            useRTH=True
        )

        self.ib.sleep(0.3)

        if not bars or len(bars) < 6:
            return None

        # Current price
        self.ib.reqMktData(contract)
        self.ib.sleep(0.3)
        ticker = self.ib.ticker(contract)

        if ticker.last:
            current = ticker.last
        elif ticker.bid and ticker.ask:
            current = (ticker.bid + ticker.ask) / 2
        else:
            return None

        # Calculate metrics
        df = pd.DataFrame([{
            'open': b.open,
            'high': b.high,
            'low': b.low,
            'close': b.close,
            'volume': b.volume
        } for b in bars])

        # Opening range (first 5-15 min)
        opening_range_high = df.head(3)['high'].max()
        opening_range_low = df.head(3)['low'].min()

        # VWAP
        df['typical_price'] = (df['high'] + df['low'] + df['close']) / 3
        df['volume_price'] = df['typical_price'] * df['volume']
        vwap = df['volume_price'].sum() / df['volume'].sum()

        # Consecutive bars
        green_bars = 0
        red_bars = 0
        for _, row in df.tail(6).iterrows():
            if row['close'] > row['open']:
                green_bars += 1
                red_bars = 0
            elif row['close'] < row['open']:
                red_bars += 1
                green_bars = 0

        # Price change
        first_close = df.iloc[0]['close']
        price_change_pct = ((current - first_close) / first_close) * 100

        # Volume analysis
        avg_volume = df['volume'].mean()
        recent_volume = df.tail(3)['volume'].mean()
        volume_surge = recent_volume / avg_volume if avg_volume > 0 else 1.0

        # Determine direction and momentum
        if green_bars >= 3 and price_change_pct > 0.5 and volume_surge > 1.3:
            direction = "BULLISH"
            momentum_score = self._calculate_momentum_score(
                green_bars, price_change_pct, volume_surge, current, vwap
            )
        elif red_bars >= 3 and price_change_pct < -0.5 and volume_surge > 1.3:
            direction = "BEARISH"
            momentum_score = self._calculate_momentum_score(
                red_bars, abs(price_change_pct), volume_surge, current, vwap
            )
        else:
            return None  # No clear momentum

        # Calculate entry/exit levels
        trade_plan = self._calculate_trade_plan(
            direction, current, opening_range_high,
            opening_range_low, vwap
        )

        # Liquidity check
        spread = ticker.ask - ticker.bid if ticker.ask and ticker.bid else 0
        spread_pct = (spread / current * 100) if current > 0 else 0
        liquidity_score = 100 - min(spread_pct * 100, 50)

        # Quality score
        quality = self._calculate_quality(
            momentum_score, volume_surge, liquidity_score,
            trade_plan['risk_reward']
        )

        # Generate alerts
        alerts = []
        if current > opening_range_high and direction == "BULLISH":
            alerts.append("🔥 BREAKOUT above opening range!")
        if volume_surge > 2.0:
            alerts.append(f"📊 Volume {volume_surge:.1f}x above average")

        signal = MomentumSignal(
            symbol=symbol,
            direction=direction,
            current_price=current,
            price_change_pct=price_change_pct,

            consecutive_green_bars=green_bars,
            consecutive_red_bars=red_bars,
            volume_surge=volume_surge,
            momentum_score=momentum_score,

            vwap=vwap,
            premarket_high=opening_range_high,
            premarket_low=opening_range_low,
            opening_range_high=opening_range_high,
            opening_range_low=opening_range_low,

            entry_price=trade_plan['entry'],
            stop_loss=trade_plan['stop'],
            profit_target_1=trade_plan['target1'],
            profit_target_2=trade_plan['target2'],
            risk_reward=trade_plan['risk_reward'],

            setup_quality=quality,
            confidence=quality,

            relative_volume=volume_surge,
            spread_pct=spread_pct,
            liquidity_score=liquidity_score,

            reason=trade_plan['reason'],
            alerts=alerts
        )

        return signal

    def _calculate_momentum_score(self, consecutive_bars: int,
                                  price_change: float, volume_surge: float,
                                  current: float, vwap: float) -> float:
        """Calculate momentum strength (0-100)"""

        score = 0

        # Consecutive bars
        score += min(consecutive_bars * 15, 45)

        # Price change
        score += min(price_change * 10, 30)

        # Volume
        score += min((volume_surge - 1) * 20, 25)

        return min(score, 100)

    def _calculate_trade_plan(self, direction: str, current: float,
                              or_high: float, or_low: float, vwap: float) -> Dict:
        """Calculate entry/stop/targets"""

        if direction == "BULLISH":
            entry = current * 1.001  # Slight pullback
            stop = min(or_low, vwap * 0.995)
            target1 = current + (current - stop) * 1.5
            target2 = current + (current - stop) * 3.0
            reason = f"Bullish momentum with {current - or_low:.2f} pts cushion"
        else:
            entry = current * 0.999
            stop = max(or_high, vwap * 1.005)
            target1 = current - (stop - current) * 1.5
            target2 = current - (stop - current) * 3.0
            reason = f"Bearish momentum with {or_high - current:.2f} pts cushion"

        risk = abs(entry - stop)
        reward = abs(target1 - entry)
        risk_reward = reward / risk if risk > 0 else 0

        return {
            'entry': entry,
            'stop': stop,
            'target1': target1,
            'target2': target2,
            'risk_reward': risk_reward,
            'reason': reason
        }

    def _calculate_quality(self, momentum_score: float, volume_surge: float,
                           liquidity_score: float, risk_reward: float) -> float:
        """Calculate setup quality"""

        score = momentum_score * 0.4
        score += min(volume_surge * 10, 25)
        score += liquidity_score * 0.2
        score += min(risk_reward * 10, 15)

        return min(score, 100)

    def _display_results(self, signals: List[MomentumSignal]):
        """Display results"""

        if not signals:
            print("\n❌ No momentum setups found")
            return

        print(f"\n✅ Found {len(signals)} momentum signals")
        print("\n" + "="*80)
        print("TOP MOMENTUM SETUPS")
        print("="*80)

        for i, sig in enumerate(signals[:5], 1):
            print(f"\n#{i} - {sig.symbol} - {sig.direction}")
            print(f"   Momentum Score: {sig.momentum_score:.0f}/100")
            print(f"   Price Change: {sig.price_change_pct:+.2f}%")
            print(f"   Volume: {sig.volume_surge:.1f}x")
            print(f"   Entry: ${sig.entry_price:.2f}")
            print(f"   Stop: ${sig.stop_loss:.2f}")
            print(f"   Target 1: ${sig.profit_target_1:.2f}")
            print(f"   Target 2: ${sig.profit_target_2:.2f}")
            print(f"   R:R = {sig.risk_reward:.2f}")
            if sig.alerts:
                for alert in sig.alerts:
                    print(f"   {alert}")
            print(f"   💡 {sig.reason}")

    def get_best_setup(self) -> Optional[MomentumSignal]:
        """Return best momentum setup"""
        if self.signals:
            return self.signals[0]
        return None