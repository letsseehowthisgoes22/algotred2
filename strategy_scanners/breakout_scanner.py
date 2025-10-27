"""
BREAKOUT SCANNER - Technical breakout opportunities
Detects stocks breaking through key resistance levels with volume
"""

from ib_insync import *
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass
import structlog

logger = structlog.get_logger()


@dataclass
class BreakoutSignal:
    """Breakout signal"""
    symbol: str
    direction: str  # "BULLISH" or "BEARISH"
    breakout_type: str  # "52W_HIGH", "CONSOLIDATION", "RANGE", "TRIANGLE"

    current_price: float
    breakout_level: float
    distance_from_breakout_pct: float

    # Technical context
    consolidation_days: int
    tightness_score: float  # How tight the consolidation (0-100)
    volume_confirmation: bool
    volume_ratio: float

    # Pattern recognition
    pattern_quality: float  # 0-100
    false_breakout_risk: float  # 0-100
    retest_probability: float  # 0-100

    # Entry parameters
    entry_price: float
    stop_loss: float
    profit_target_1: float
    profit_target_2: float
    risk_reward: float

    # Scoring
    setup_quality: float
    confidence: float

    # Additional context
    ma_alignment: bool  # Are moving averages stacked properly?
    relative_strength: float  # vs SPY
    sector_strength: float

    reason: str
    catalysts: List[str]


class BreakoutScanner:
    """
    Scans for technical breakout opportunities
    Focuses on consolidation breakouts and resistance breaks
    """

    def __init__(self, ib: IB, market_conditions: Dict):
        self.ib = ib
        self.market_conditions = market_conditions
        self.signals: List[BreakoutSignal] = []

        # Universe - focus on stocks that breakout well
        self.universe = [
            'SPY', 'QQQ', 'IWM',
            'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'TSLA', 'META',
            'AMD', 'NFLX', 'CRM', 'ADBE', 'SHOP', 'SQ',
            'XLK', 'XLF', 'XLE'
        ]

    def scan(self) -> List[BreakoutSignal]:
        """Execute breakout scan"""

        print("\n" + "="*80)
        print("🔺 BREAKOUT SCANNER - Technical Breakouts")
        print("="*80)

        signals = []

        for symbol in self.universe:
            try:
                signal = self._analyze_breakout(symbol)
                if signal and signal.setup_quality >= 70:
                    signals.append(signal)

            except Exception as e:
                logger.error("breakout_scan_error", symbol=symbol, error=str(e))
                continue

        signals.sort(key=lambda x: x.setup_quality, reverse=True)
        self.signals = signals

        self._display_results(signals[:10])

        return signals

    def _analyze_breakout(self, symbol: str) -> Optional[BreakoutSignal]:
        """Analyze breakout setup"""

        contract = Stock(symbol, 'SMART', 'USD')
        self.ib.qualifyContracts(contract)

        # Get daily data (60 days for pattern recognition)
        bars = self.ib.reqHistoricalData(
            contract,
            endDateTime='',
            durationStr='60 D',
            barSizeSetting='1 day',
            whatToShow='TRADES',
            useRTH=True
        )

        self.ib.sleep(0.3)

        if not bars or len(bars) < 30:
            return None

        # Current price
        self.ib.reqMktData(contract)
        self.ib.sleep(0.3)
        ticker = self.ib.ticker(contract)

        current = ticker.last if ticker.last else (ticker.bid + ticker.ask) / 2 if ticker.bid and ticker.ask else None
        if not current:
            return None

        # Build DataFrame
        df = pd.DataFrame([{
            'open': b.open,
            'high': b.high,
            'low': b.low,
            'close': b.close,
            'volume': b.volume
        } for b in bars])

        # Calculate moving averages
        df['ma20'] = df['close'].rolling(20).mean()
        df['ma50'] = df['close'].rolling(50).mean()

        # Find potential breakout levels
        breakout_level, breakout_type, consolidation_days = self._identify_breakout_level(df, current)

        if not breakout_level:
            return None  # No clear breakout setup

        distance_from_breakout = ((current - breakout_level) / breakout_level) * 100

        # Only consider if close to or just above breakout
        if not (-2 < distance_from_breakout < 5):
            return None

        # Determine direction
        direction = "BULLISH" if distance_from_breakout >= 0 else "BEARISH"

        # Calculate consolidation tightness
        tightness = self._calculate_consolidation_tightness(df, consolidation_days)

        # Volume analysis
        recent_volume = df['volume'].tail(5).mean()
        avg_volume = df['volume'].tail(20).mean()
        volume_ratio = recent_volume / avg_volume if avg_volume > 0 else 1.0
        volume_confirmation = volume_ratio > 1.2

        # Pattern quality
        pattern_quality = self._calculate_pattern_quality(
            df, breakout_level, consolidation_days, tightness, volume_confirmation
        )

        # False breakout risk
        false_breakout_risk = self._assess_false_breakout_risk(df, breakout_level)

        # Retest probability
        retest_prob = self._calculate_retest_probability(distance_from_breakout, volume_confirmation)

        # MA alignment
        ma_aligned = (df['ma20'].iloc[-1] > df['ma50'].iloc[-1] if direction == "BULLISH"
                      else df['ma20'].iloc[-1] < df['ma50'].iloc[-1])

        # Relative strength (vs SPY)
        relative_strength = self._calculate_relative_strength(symbol)

        # Sector strength
        sector_strength = 70  # Simplified

        # Calculate entry/exit
        trade_plan = self._calculate_breakout_trade_plan(
            direction, current, breakout_level, df
        )

        # Catalysts
        catalysts = []
        if consolidation_days > 20:
            catalysts.append(f"{consolidation_days} days consolidation")
        if volume_confirmation:
            catalysts.append(f"Volume surge: {volume_ratio:.1f}x")
        if ma_aligned:
            catalysts.append("MA alignment")

        # Quality score
        quality = self._calculate_quality(
            pattern_quality, tightness, volume_confirmation,
            ma_aligned, trade_plan['risk_reward'], false_breakout_risk
        )

        signal = BreakoutSignal(
            symbol=symbol,
            direction=direction,
            breakout_type=breakout_type,

            current_price=current,
            breakout_level=breakout_level,
            distance_from_breakout_pct=distance_from_breakout,

            consolidation_days=consolidation_days,
            tightness_score=tightness,
            volume_confirmation=volume_confirmation,
            volume_ratio=volume_ratio,

            pattern_quality=pattern_quality,
            false_breakout_risk=false_breakout_risk,
            retest_probability=retest_prob,

            entry_price=trade_plan['entry'],
            stop_loss=trade_plan['stop'],
            profit_target_1=trade_plan['target1'],
            profit_target_2=trade_plan['target2'],
            risk_reward=trade_plan['risk_reward'],

            setup_quality=quality,
            confidence=quality,

            ma_alignment=ma_aligned,
            relative_strength=relative_strength,
            sector_strength=sector_strength,

            reason=trade_plan['reason'],
            catalysts=catalysts
        )

        return signal

    def _identify_breakout_level(self, df: pd.DataFrame, current: float) -> tuple:
        """Identify the breakout level and type"""

        # Check 52-week high
        week_52_high = df['high'].max()
        if current >= week_52_high * 0.995:
            return week_52_high, "52W_HIGH", len(df)

        # Check consolidation breakout (tight range for 10+ days)
        for lookback in [10, 15, 20, 30]:
            recent = df.tail(lookback)
            high = recent['high'].max()
            low = recent['low'].min()
            range_pct = ((high - low) / low) * 100

            # Tight consolidation = range < 10%
            if range_pct < 10:
                # Is current price breaking above the range?
                if current >= high * 0.998:
                    return high, "CONSOLIDATION", lookback

        # Check resistance level (price tested multiple times)
        resistance = self._find_resistance_level(df, current)
        if resistance and current >= resistance * 0.998:
            return resistance, "RESISTANCE", 20

        return None, None, 0

    def _find_resistance_level(self, df: pd.DataFrame, current: float) -> Optional[float]:
        """Find resistance level that's been tested multiple times"""

        # Look for prices within 2% of current that have been hit 2+ times
        highs = df['high'].tail(30)

        for test_price in np.linspace(current * 0.95, current * 1.05, 20):
            touches = sum((highs >= test_price * 0.98) & (highs <= test_price * 1.02))
            if touches >= 2:
                return test_price

        return None

    def _calculate_consolidation_tightness(self, df: pd.DataFrame, days: int) -> float:
        """Calculate how tight the consolidation is (0-100)"""

        if days == 0:
            return 0

        recent = df.tail(days)
        high = recent['high'].max()
        low = recent['low'].min()
        range_pct = ((high - low) / low) * 100

        # Tighter range = higher score
        if range_pct < 3:
            return 95
        elif range_pct < 5:
            return 85
        elif range_pct < 8:
            return 70
        elif range_pct < 12:
            return 50
        else:
            return 30

    def _calculate_pattern_quality(self, df: pd.DataFrame, breakout_level: float,
                                   consol_days: int, tightness: float, volume_conf: bool) -> float:
        """Calculate overall pattern quality (0-100)"""

        score = 0

        # Consolidation duration
        if consol_days > 20:
            score += 30
        elif consol_days > 10:
            score += 20
        else:
            score += 10

        # Tightness
        score += tightness * 0.3

        # Volume confirmation
        score += 20 if volume_conf else 0

        # Price action (higher lows during consolidation)
        recent = df.tail(consol_days)
        lows = recent['low'].values
        higher_lows = sum(1 for i in range(1, len(lows)) if lows[i] > lows[i-1])
        if higher_lows > len(lows) * 0.5:
            score += 20

        return min(score, 100)

    def _assess_false_breakout_risk(self, df: pd.DataFrame, breakout_level: float) -> float:
        """Assess risk of false breakout (0-100, higher = more risk)"""

        risk = 50  # Base

        # Check recent failed breakouts
        recent_highs = df['high'].tail(10)
        failed_breakouts = sum(1 for h in recent_highs if h >= breakout_level * 0.99)

        if failed_breakouts >= 3:
            risk += 20
        elif failed_breakouts >= 2:
            risk += 10

        # Check if on low volume
        recent_volume = df['volume'].tail(5).mean()
        avg_volume = df['volume'].mean()
        if recent_volume < avg_volume * 0.8:
            risk += 15

        return min(risk, 100)

    def _calculate_retest_probability(self, distance_from_breakout: float, volume_conf: bool) -> float:
        """Probability of retesting breakout level (0-100)"""

        # Just above breakout = high retest probability
        if 0 <= distance_from_breakout < 1:
            prob = 70
        elif 1 <= distance_from_breakout < 3:
            prob = 50
        elif 3 <= distance_from_breakout < 5:
            prob = 30
        else:
            prob = 60  # Below breakout = likely to retest

        # Volume reduces retest probability
        if volume_conf:
            prob -= 15

        return max(0, min(100, prob))

    def _calculate_relative_strength(self, symbol: str) -> float:
        """Calculate relative strength vs SPY (simplified)"""
        # Would compare % change vs SPY over various timeframes
        return 60  # Placeholder

    def _calculate_breakout_trade_plan(self, direction: str, current: float,
                                       breakout_level: float, df: pd.DataFrame) -> Dict:
        """Calculate trade parameters"""

        if direction == "BULLISH":
            entry = max(current, breakout_level * 1.002)  # Slight above breakout

            # Stop below breakout
            stop = breakout_level * 0.97

            # Targets based on consolidation range
            recent_range = df['high'].tail(20).max() - df['low'].tail(20).min()
            target1 = entry + (recent_range * 1.0)
            target2 = entry + (recent_range * 2.0)

            reason = f"Bullish breakout above ${breakout_level:.2f}"
        else:
            entry = min(current, breakout_level * 0.998)
            stop = breakout_level * 1.03

            recent_range = df['high'].tail(20).max() - df['low'].tail(20).min()
            target1 = entry - (recent_range * 1.0)
            target2 = entry - (recent_range * 2.0)

            reason = f"Bearish breakdown below ${breakout_level:.2f}"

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

    def _calculate_quality(self, pattern_quality: float, tightness: float,
                           volume_conf: bool, ma_aligned: bool, risk_reward: float,
                           false_breakout_risk: float) -> float:
        """Calculate setup quality"""

        score = pattern_quality * 0.4
        score += tightness * 0.2
        score += 15 if volume_conf else 0
        score += 10 if ma_aligned else 0
        score += min(risk_reward * 8, 15)
        score -= false_breakout_risk * 0.2

        return max(0, min(100, score))

    def _display_results(self, signals: List[BreakoutSignal]):
        """Display results"""

        if not signals:
            print("\n❌ No breakout setups found")
            return

        print(f"\n✅ Found {len(signals)} breakout signals")
        print("\n" + "="*80)
        print("TOP BREAKOUT SETUPS")
        print("="*80)

        for i, sig in enumerate(signals[:5], 1):
            print(f"\n#{i} - {sig.symbol} - {sig.direction} {sig.breakout_type}")
            print(f"   Quality: {sig.setup_quality:.0f}/100")
            print(f"   Breakout Level: ${sig.breakout_level:.2f}")
            print(f"   Current: ${sig.current_price:.2f} ({sig.distance_from_breakout_pct:+.1f}%)")
            print(f"   Consolidation: {sig.consolidation_days} days, Tightness: {sig.tightness_score:.0f}/100")
            print(f"   Volume: {sig.volume_ratio:.1f}x {'✓' if sig.volume_confirmation else '✗'}")
            print(f"   Entry: ${sig.entry_price:.2f}")
            print(f"   Stop: ${sig.stop_loss:.2f}")
            print(f"   Targets: ${sig.profit_target_1:.2f} / ${sig.profit_target_2:.2f}")
            print(f"   R:R = {sig.risk_reward:.2f}")
            print(f"   False Breakout Risk: {sig.false_breakout_risk:.0f}/100")
            if sig.catalysts:
                print(f"   Catalysts: {', '.join(sig.catalysts)}")
            print(f"   💡 {sig.reason}")

    def get_best_setup(self) -> Optional[BreakoutSignal]:
        """Return best setup"""
        if self.signals:
            return self.signals[0]
        return None