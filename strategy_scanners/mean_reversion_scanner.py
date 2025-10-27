"""
MEAN REVERSION SCANNER - Oversold bounce opportunities
Detects extreme moves that are likely to revert
Best for choppy/ranging markets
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
class MeanReversionSignal:
    """Mean reversion signal"""
    symbol: str
    direction: str  # "BOUNCE" or "FADE"
    current_price: float
    deviation_from_mean: float  # % deviation

    # Technical indicators
    rsi: float
    bb_position: float  # Position relative to Bollinger Bands (0-1)
    distance_from_vwap_pct: float
    distance_from_ma20_pct: float

    # Reversion metrics
    overextension_score: float  # 0-100
    volume_confirmation: bool
    time_at_extreme: int  # Minutes at extreme level

    # Historical reversion
    historical_reversion_rate: float  # % of time it reverts
    avg_reversion_time: float  # Hours

    # Entry parameters
    entry_price: float
    stop_loss: float
    profit_target: float
    risk_reward: float
    time_stop: float  # Hours before exiting if no move

    # Scoring
    setup_quality: float
    confidence: float

    # Context
    support_level: float
    resistance_level: float
    near_support: bool
    near_resistance: bool

    reason: str
    warnings: List[str]


class MeanReversionScanner:
    """
    Scans for mean reversion opportunities
    Focuses on oversold bounces and overbought fades
    """

    def __init__(self, ib: IB, market_conditions: Dict):
        self.ib = ib
        self.market_conditions = market_conditions
        self.signals: List[MeanReversionSignal] = []

        # Universe - focus on liquid names that mean revert well
        self.universe = [
            'SPY', 'QQQ', 'IWM',
            'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA', 'META',
            'XLF', 'XLE', 'XLK', 'XLV', 'GLD', 'TLT'
        ]

    def scan(self) -> List[MeanReversionSignal]:
        """Execute mean reversion scan"""

        print("\n" + "="*80)
        print("📉 MEAN REVERSION SCANNER - Oversold Bounces & Overbought Fades")
        print("="*80)

        signals = []

        for symbol in self.universe:
            try:
                signal = self._analyze_reversion(symbol)
                if signal and signal.setup_quality >= 65:
                    signals.append(signal)

            except Exception as e:
                logger.error("reversion_scan_error", symbol=symbol, error=str(e))
                continue

        signals.sort(key=lambda x: x.overextension_score, reverse=True)
        self.signals = signals

        self._display_results(signals[:10])

        return signals

    def _analyze_reversion(self, symbol: str) -> Optional[MeanReversionSignal]:
        """Analyze mean reversion setup"""

        contract = Stock(symbol, 'SMART', 'USD')
        self.ib.qualifyContracts(contract)

        # Get intraday data (1-day, 5-min bars)
        bars_intraday = self.ib.reqHistoricalData(
            contract,
            endDateTime='',
            durationStr='1 D',
            barSizeSetting='5 mins',
            whatToShow='TRADES',
            useRTH=True
        )

        self.ib.sleep(0.3)

        # Get daily data for context
        bars_daily = self.ib.reqHistoricalData(
            contract,
            endDateTime='',
            durationStr='20 D',
            barSizeSetting='1 day',
            whatToShow='TRADES',
            useRTH=True
        )

        self.ib.sleep(0.3)

        if not bars_intraday or len(bars_intraday) < 20:
            return None

        if not bars_daily or len(bars_daily) < 20:
            return None

        # Current price
        self.ib.reqMktData(contract)
        self.ib.sleep(0.3)
        ticker = self.ib.ticker(contract)

        current = ticker.last if ticker.last else (ticker.bid + ticker.ask) / 2 if ticker.bid and ticker.ask else None
        if not current:
            return None

        # Build DataFrames
        df_intraday = pd.DataFrame([{
            'close': b.close,
            'high': b.high,
            'low': b.low,
            'volume': b.volume
        } for b in bars_intraday])

        df_daily = pd.DataFrame([{
            'close': b.close,
            'high': b.high,
            'low': b.low
        } for b in bars_daily])

        # Calculate indicators
        # RSI
        delta = df_daily['close'].diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean()
        loss = -delta.where(delta < 0, 0).rolling(14).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs.iloc[-1]))

        # Bollinger Bands (20-period daily)
        bb_middle = df_daily['close'].rolling(20).mean().iloc[-1]
        bb_std = df_daily['close'].rolling(20).std().iloc[-1]
        bb_upper = bb_middle + (2 * bb_std)
        bb_lower = bb_middle - (2 * bb_std)

        # BB position (0 = at lower band, 1 = at upper band)
        bb_position = (current - bb_lower) / (bb_upper - bb_lower) if (bb_upper - bb_lower) > 0 else 0.5

        # VWAP (intraday)
        df_intraday['typical'] = (df_intraday['high'] + df_intraday['low'] + df_intraday['close']) / 3
        df_intraday['vp'] = df_intraday['typical'] * df_intraday['volume']
        vwap = df_intraday['vp'].sum() / df_intraday['volume'].sum()

        distance_from_vwap_pct = ((current - vwap) / vwap) * 100

        # MA20
        ma20 = df_daily['close'].rolling(20).mean().iloc[-1]
        distance_from_ma20_pct = ((current - ma20) / ma20) * 100

        # Support/Resistance
        recent_lows = df_daily['low'].tail(10)
        recent_highs = df_daily['high'].tail(10)
        support = recent_lows.min()
        resistance = recent_highs.max()

        near_support = (current - support) / support < 0.02
        near_resistance = (resistance - current) / current < 0.02

        # Determine if oversold or overbought
        oversold = (rsi < 30 and bb_position < 0.1 and distance_from_vwap_pct < -1.5)
        overbought = (rsi > 70 and bb_position > 0.9 and distance_from_vwap_pct > 1.5)

        if not (oversold or overbought):
            return None  # Not extreme enough

        direction = "BOUNCE" if oversold else "FADE"

        # Overextension score
        overextension = self._calculate_overextension_score(
            rsi, bb_position, abs(distance_from_vwap_pct), abs(distance_from_ma20_pct)
        )

        # Volume confirmation
        recent_volume = df_intraday['volume'].tail(6).sum()
        avg_volume = df_intraday['volume'].mean() * 6
        volume_confirmation = recent_volume > avg_volume * 1.2

        # Time at extreme (count consecutive 5-min bars in extreme territory)
        time_at_extreme = 0
        threshold = 30 if direction == "BOUNCE" else 70
        # Simplified - would need to calculate intraday RSI

        # Historical reversion analysis
        reversion_rate = self._analyze_historical_reversion(df_daily, direction)

        # Calculate entry/exit
        trade_plan = self._calculate_reversion_trade_plan(
            direction, current, support, resistance,
            vwap, ma20, bb_middle
        )

        # Quality score
        quality = self._calculate_quality(
            overextension, volume_confirmation, reversion_rate,
            near_support if direction == "BOUNCE" else near_resistance,
            trade_plan['risk_reward']
        )

        # Warnings
        warnings = []
        if not volume_confirmation:
            warnings.append("⚠️ Low volume - wait for confirmation")
        if reversion_rate < 60:
            warnings.append(f"⚠️ Historical reversion rate only {reversion_rate:.0f}%")

        signal = MeanReversionSignal(
            symbol=symbol,
            direction=direction,
            current_price=current,
            deviation_from_mean=distance_from_ma20_pct,

            rsi=rsi,
            bb_position=bb_position,
            distance_from_vwap_pct=distance_from_vwap_pct,
            distance_from_ma20_pct=distance_from_ma20_pct,

            overextension_score=overextension,
            volume_confirmation=volume_confirmation,
            time_at_extreme=time_at_extreme,

            historical_reversion_rate=reversion_rate,
            avg_reversion_time=4.0,  # Simplified

            entry_price=trade_plan['entry'],
            stop_loss=trade_plan['stop'],
            profit_target=trade_plan['target'],
            risk_reward=trade_plan['risk_reward'],
            time_stop=trade_plan['time_stop'],

            setup_quality=quality,
            confidence=quality,

            support_level=support,
            resistance_level=resistance,
            near_support=near_support,
            near_resistance=near_resistance,

            reason=trade_plan['reason'],
            warnings=warnings
        )

        return signal

    def _calculate_overextension_score(self, rsi: float, bb_pos: float,
                                       vwap_dev: float, ma_dev: float) -> float:
        """Calculate how overextended the move is (0-100)"""

        score = 0

        # RSI contribution
        if rsi < 30:
            score += (30 - rsi) * 2
        elif rsi > 70:
            score += (rsi - 70) * 2

        # BB position
        if bb_pos < 0.1:
            score += (0.1 - bb_pos) * 200
        elif bb_pos > 0.9:
            score += (bb_pos - 0.9) * 200

        # VWAP deviation
        score += min(vwap_dev * 5, 25)

        # MA deviation
        score += min(ma_dev * 3, 20)

        return min(score, 100)

    def _analyze_historical_reversion(self, df: pd.DataFrame, direction: str) -> float:
        """Analyze how often similar setups reverted"""

        # Simplified - check when RSI hit extremes
        delta = df['close'].diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean()
        loss = -delta.where(delta < 0, 0).rolling(14).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))

        reverted = 0
        total = 0

        for i in range(14, len(df) - 3):
            if direction == "BOUNCE" and df['rsi'].iloc[i] < 30:
                total += 1
                # Check if it bounced in next 3 days
                if df['close'].iloc[i+3] > df['close'].iloc[i]:
                    reverted += 1
            elif direction == "FADE" and df['rsi'].iloc[i] > 70:
                total += 1
                if df['close'].iloc[i+3] < df['close'].iloc[i]:
                    reverted += 1

        return (reverted / total * 100) if total > 0 else 50

    def _calculate_reversion_trade_plan(self, direction: str, current: float,
                                        support: float, resistance: float,
                                        vwap: float, ma20: float, bb_middle: float) -> Dict:
        """Calculate trade parameters"""

        if direction == "BOUNCE":
            # Long setup
            entry = current * 0.999  # Small pullback
            stop = min(support * 0.98, current * 0.97)
            target = min(vwap, ma20, bb_middle)  # Revert to mean
            time_stop = 6.0  # Exit if no move in 6 hours
            reason = f"Oversold bounce - target mean reversion to ${target:.2f}"
        else:
            # Short/fade setup
            entry = current * 1.001
            stop = max(resistance * 1.02, current * 1.03)
            target = max(vwap, ma20, bb_middle)
            time_stop = 6.0
            reason = f"Overbought fade - target mean reversion to ${target:.2f}"

        risk = abs(entry - stop)
        reward = abs(target - entry)
        risk_reward = reward / risk if risk > 0 else 0

        return {
            'entry': entry,
            'stop': stop,
            'target': target,
            'risk_reward': risk_reward,
            'time_stop': time_stop,
            'reason': reason
        }

    def _calculate_quality(self, overextension: float, volume_conf: bool,
                           reversion_rate: float, near_level: bool,
                           risk_reward: float) -> float:
        """Calculate setup quality"""

        score = overextension * 0.4
        score += 15 if volume_conf else 0
        score += (reversion_rate / 100) * 20
        score += 15 if near_level else 0
        score += min(risk_reward * 8, 10)

        return min(score, 100)

    def _display_results(self, signals: List[MeanReversionSignal]):
        """Display results"""

        if not signals:
            print("\n❌ No mean reversion setups found")
            return

        print(f"\n✅ Found {len(signals)} mean reversion signals")
        print("\n" + "="*80)
        print("TOP MEAN REVERSION SETUPS")
        print("="*80)

        for i, sig in enumerate(signals[:5], 1):
            print(f"\n#{i} - {sig.symbol} - {sig.direction}")
            print(f"   Overextension: {sig.overextension_score:.0f}/100")
            print(f"   RSI: {sig.rsi:.1f}")
            print(f"   BB Position: {sig.bb_position:.2f}")
            print(f"   From VWAP: {sig.distance_from_vwap_pct:+.2f}%")
            print(f"   Historical Reversion: {sig.historical_reversion_rate:.0f}%")
            print(f"   Entry: ${sig.entry_price:.2f}")
            print(f"   Stop: ${sig.stop_loss:.2f}")
            print(f"   Target: ${sig.profit_target:.2f}")
            print(f"   R:R = {sig.risk_reward:.2f}")
            print(f"   Time Stop: {sig.time_stop:.0f} hours")
            if sig.warnings:
                for warning in sig.warnings:
                    print(f"   {warning}")
            print(f"   💡 {sig.reason}")

    def get_best_setup(self) -> Optional[MeanReversionSignal]:
        """Return best setup"""
        if self.signals:
            return self.signals[0]
        return None