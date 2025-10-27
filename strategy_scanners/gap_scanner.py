"""
GAP SCANNER - Pre-market gap analysis and trade thesis
Analyzes gap size, volume, historical behavior, sector correlation
Outputs specific trade setups with entry/exit parameters
"""

from ib_insync import *
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import structlog

logger = structlog.get_logger()


@dataclass
class GapSignal:
    """Individual gap trading signal"""
    symbol: str
    gap_type: str  # "GAP_UP", "GAP_DOWN"
    gap_pct: float
    current_price: float
    yesterday_close: float
    premarket_high: float
    premarket_low: float
    volume_ratio: float

    # Gap behavior analysis
    historical_fill_rate: float  # % of time gaps like this fill
    support_level: float
    resistance_level: float

    # Trade thesis
    thesis: str  # "FADE", "FOLLOW", "WAIT"
    entry_price: float
    stop_loss: float
    profit_target: float
    risk_reward: float

    # Scoring
    setup_quality: float  # 0-100
    confidence: float     # 0-100

    # Context
    sector: str
    sector_aligned: bool
    news_catalyst: Optional[str]
    earnings_proximity: int  # Days to earnings

    reason: str


class GapScanner:
    """
    Deep gap analysis scanner
    Determines whether to fade or follow the gap
    """

    def __init__(self, ib: IB, market_conditions: Dict):
        self.ib = ib
        self.market_conditions = market_conditions
        self.signals: List[GapSignal] = []

        # Watchlist
        self.universe = [
            'SPY', 'QQQ', 'IWM',
            'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'TSLA', 'META',
            'XLF', 'XLE', 'XLK', 'XLV', 'XLI', 'XLY'
        ]

    def scan(self) -> List[GapSignal]:
        """
        Execute gap scan
        Returns prioritized list of gap signals
        """

        print("\n" + "="*80)
        print("📊 GAP SCANNER - Deep Analysis")
        print("="*80)

        signals = []

        for symbol in self.universe:
            try:
                signal = self._analyze_gap(symbol)
                if signal and signal.setup_quality >= 60:
                    signals.append(signal)

            except Exception as e:
                logger.error("gap_scan_error", symbol=symbol, error=str(e))
                continue

        # Sort by quality
        signals.sort(key=lambda x: x.setup_quality, reverse=True)
        self.signals = signals

        # Display results
        self._display_results(signals[:10])

        return signals

    def _analyze_gap(self, symbol: str) -> Optional[GapSignal]:
        """Deep gap analysis for single symbol"""

        contract = Stock(symbol, 'SMART', 'USD')
        self.ib.qualifyContracts(contract)

        # Get historical data (30 days)
        bars = self.ib.reqHistoricalData(
            contract,
            endDateTime='',
            durationStr='30 D',
            barSizeSetting='1 day',
            whatToShow='TRADES',
            useRTH=True
        )

        self.ib.sleep(0.3)

        if not bars or len(bars) < 10:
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

        yesterday_close = bars[-1].close
        gap_pct = ((current - yesterday_close) / yesterday_close) * 100

        # Only analyze significant gaps
        if abs(gap_pct) < 0.5:
            return None

        gap_type = "GAP_UP" if gap_pct > 0 else "GAP_DOWN"

        # Get pre-market range (estimate)
        premarket_high = current * 1.01
        premarket_low = current * 0.99

        # Volume analysis
        recent_volumes = [b.volume for b in bars[-5:]]
        avg_volume = np.mean(recent_volumes)
        current_volume = bars[-1].volume
        volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1.0

        # Historical gap behavior
        fill_rate = self._analyze_historical_gaps(bars, gap_type)

        # Support/Resistance levels
        support, resistance = self._find_key_levels(bars, current)

        # Determine trade thesis
        thesis_data = self._determine_thesis(
            gap_pct, fill_rate, volume_ratio,
            current, support, resistance
        )

        # Sector alignment
        sector = self._get_sector(symbol)
        sector_aligned = self._check_sector_alignment(sector, gap_type)

        # News/earnings check
        news_catalyst = self._check_news_catalyst(symbol)
        earnings_days = self._days_to_earnings(symbol)

        # Calculate quality score
        quality = self._calculate_quality_score(
            gap_pct, volume_ratio, fill_rate,
            sector_aligned, thesis_data['risk_reward']
        )

        signal = GapSignal(
            symbol=symbol,
            gap_type=gap_type,
            gap_pct=gap_pct,
            current_price=current,
            yesterday_close=yesterday_close,
            premarket_high=premarket_high,
            premarket_low=premarket_low,
            volume_ratio=volume_ratio,

            historical_fill_rate=fill_rate,
            support_level=support,
            resistance_level=resistance,

            thesis=thesis_data['thesis'],
            entry_price=thesis_data['entry'],
            stop_loss=thesis_data['stop'],
            profit_target=thesis_data['target'],
            risk_reward=thesis_data['risk_reward'],

            setup_quality=quality,
            confidence=quality,

            sector=sector,
            sector_aligned=sector_aligned,
            news_catalyst=news_catalyst,
            earnings_proximity=earnings_days,

            reason=thesis_data['reason']
        )

        return signal

    def _analyze_historical_gaps(self, bars, gap_type: str) -> float:
        """
        Analyze how similar gaps behaved historically
        Returns fill rate %
        """

        gaps_analyzed = 0
        gaps_filled = 0

        for i in range(1, len(bars)):
            prev_close = bars[i-1].close
            today_open = bars[i].open
            today_high = bars[i].high
            today_low = bars[i].low

            gap = ((today_open - prev_close) / prev_close) * 100

            if abs(gap) < 0.3:
                continue

            # Only look at same-direction gaps
            if (gap > 0 and gap_type == "GAP_DOWN") or (gap < 0 and gap_type == "GAP_UP"):
                continue

            gaps_analyzed += 1

            # Check if gap filled
            if gap > 0:  # Gap up
                if today_low <= prev_close:
                    gaps_filled += 1
            else:  # Gap down
                if today_high >= prev_close:
                    gaps_filled += 1

        if gaps_analyzed == 0:
            return 50.0

        return (gaps_filled / gaps_analyzed) * 100

    def _find_key_levels(self, bars, current_price: float) -> Tuple[float, float]:
        """Find nearest support and resistance"""

        highs = [b.high for b in bars[-20:]]
        lows = [b.low for b in bars[-20:]]

        # Support: highest low below current price
        support_candidates = [l for l in lows if l < current_price]
        support = max(support_candidates) if support_candidates else current_price * 0.95

        # Resistance: lowest high above current price
        resistance_candidates = [h for h in highs if h > current_price]
        resistance = min(resistance_candidates) if resistance_candidates else current_price * 1.05

        return support, resistance

    def _determine_thesis(self, gap_pct: float, fill_rate: float,
                          volume_ratio: float, current: float,
                          support: float, resistance: float) -> Dict:
        """
        Determine whether to FADE, FOLLOW, or WAIT
        """

        # FADE THE GAP - Expect mean reversion
        if fill_rate > 60 and volume_ratio < 1.5:
            if gap_pct > 0:  # Gap up, short/sell
                thesis = "FADE"
                entry = current * 0.998  # Slightly below current
                stop = resistance
                target = support
                reason = f"Gap has {fill_rate:.0f}% fill rate, low volume confirmation"
            else:  # Gap down, buy
                thesis = "FADE"
                entry = current * 1.002
                stop = support
                target = resistance
                reason = f"Gap has {fill_rate:.0f}% fill rate, oversold bounce likely"

        # FOLLOW THE GAP - Momentum play
        elif fill_rate < 40 and volume_ratio > 1.5:
            if gap_pct > 0:  # Gap up, buy continuation
                thesis = "FOLLOW"
                entry = current * 1.002
                stop = support
                target = resistance
                reason = f"Only {fill_rate:.0f}% fill rate, strong volume, continuation likely"
            else:  # Gap down, short continuation
                thesis = "FOLLOW"
                entry = current * 0.998
                stop = resistance
                target = support
                reason = f"Only {fill_rate:.0f}% fill rate, strong selling, breakdown likely"

        # WAIT - Unclear setup
        else:
            thesis = "WAIT"
            entry = current
            stop = current * 0.97
            target = current * 1.03
            reason = f"Mixed signals - fill rate {fill_rate:.0f}%, volume {volume_ratio:.1f}x"

        risk = abs(entry - stop)
        reward = abs(target - entry)
        risk_reward = reward / risk if risk > 0 else 0

        return {
            'thesis': thesis,
            'entry': entry,
            'stop': stop,
            'target': target,
            'risk_reward': risk_reward,
            'reason': reason
        }

    def _get_sector(self, symbol: str) -> str:
        """Get sector for symbol"""
        sectors = {
            'XLK': 'Technology', 'XLF': 'Financials', 'XLE': 'Energy',
            'XLV': 'Healthcare', 'XLI': 'Industrials', 'XLY': 'Consumer',
            'XLP': 'Staples', 'XLB': 'Materials', 'XLU': 'Utilities'
        }

        # Simplified - in production use proper sector mapping
        tech = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'META', 'TSLA']

        if symbol in tech or symbol == 'QQQ' or symbol == 'XLK':
            return 'Technology'
        return 'General'

    def _check_sector_alignment(self, sector: str, gap_type: str) -> bool:
        """Check if sector is moving in same direction"""
        # Simplified - check from market conditions
        return True

    def _check_news_catalyst(self, symbol: str) -> Optional[str]:
        """Check for news catalyst"""
        # Would integrate with news API
        return None

    def _days_to_earnings(self, symbol: str) -> int:
        """Days until next earnings"""
        # Would integrate with earnings calendar
        return 30

    def _calculate_quality_score(self, gap_pct: float, volume_ratio: float,
                                 fill_rate: float, sector_aligned: bool,
                                 risk_reward: float) -> float:
        """Calculate setup quality (0-100)"""

        score = 50

        # Gap size
        score += min(abs(gap_pct) * 5, 20)

        # Volume
        if volume_ratio > 1.5:
            score += 15
        elif volume_ratio > 1.2:
            score += 10

        # Historical behavior clarity
        if fill_rate > 70 or fill_rate < 30:
            score += 15  # Clear historical pattern

        # Sector alignment
        if sector_aligned:
            score += 10

        # Risk/reward
        if risk_reward > 2:
            score += 15
        elif risk_reward > 1.5:
            score += 10

        return max(0, min(100, score))

    def _display_results(self, signals: List[GapSignal]):
        """Display scan results"""

        if not signals:
            print("\n❌ No quality gap setups found")
            return

        print(f"\n✅ Found {len(signals)} gap signals")
        print("\n" + "="*80)
        print("TOP GAP SETUPS")
        print("="*80)

        for i, sig in enumerate(signals[:5], 1):
            print(f"\n#{i} - {sig.symbol} - {sig.gap_type} ({sig.gap_pct:+.2f}%)")
            print(f"   Quality: {sig.setup_quality:.0f}/100")
            print(f"   Thesis: {sig.thesis}")
            print(f"   Entry: ${sig.entry_price:.2f}")
            print(f"   Stop: ${sig.stop_loss:.2f}")
            print(f"   Target: ${sig.profit_target:.2f}")
            print(f"   R:R = {sig.risk_reward:.2f}")
            print(f"   Historical Fill Rate: {sig.historical_fill_rate:.0f}%")
            print(f"   Volume: {sig.volume_ratio:.1f}x")
            print(f"   💡 {sig.reason}")

    def get_best_setup(self) -> Optional[GapSignal]:
        """Return highest quality setup"""
        if self.signals:
            return self.signals[0]
        return None