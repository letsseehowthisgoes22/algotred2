"""
EARNINGS SCANNER - Pre/Post earnings opportunities
Identifies earnings plays with high probability setups
"""

from ib_insync import *
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from dataclasses import dataclass
import structlog

logger = structlog.get_logger()


@dataclass
class EarningsSignal:
    """Earnings play signal"""
    symbol: str
    earnings_date: datetime
    days_until_earnings: int
    timing: str  # "PRE_EARNINGS", "POST_EARNINGS"

    play_type: str  # "IV_CRUSH", "MOMENTUM", "DIRECTIONAL"
    direction: str  # "BULLISH", "BEARISH", "NEUTRAL"

    # Earnings context
    historical_move_avg: float  # Average % move post-earnings
    last_4_beats: int  # How many of last 4 earnings beat
    whisper_vs_estimate: str  # "ABOVE", "INLINE", "BELOW"

    # Options metrics
    iv_rank: float  # IV percentile
    iv_premium: float  # Current IV vs historical
    option_volume_ratio: float
    put_call_ratio: float

    # Technical setup
    pre_earnings_trend: str
    consolidation_quality: float

    # Entry parameters
    entry_price: float
    stop_loss: float
    profit_target: float
    risk_reward: float

    # Options strategy recommendation
    options_strategy: str  # "LONG_CALL", "CREDIT_SPREAD", "IRON_CONDOR", etc.
    strike_recommendation: float
    expiration_recommendation: str

    # Scoring
    setup_quality: float
    confidence: float

    reason: str
    warnings: List[str]


class EarningsScanner:
    """
    Scans for earnings trading opportunities
    Both pre and post earnings plays
    """

    def __init__(self, ib: IB, market_conditions: Dict):
        self.ib = ib
        self.market_conditions = market_conditions
        self.signals: List[EarningsSignal] = []

        # Universe - focus on liquid names with earnings soon
        self.universe = [
            'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'NVDA', 'TSLA',
            'AMD', 'NFLX', 'DIS', 'BABA', 'CRM', 'ADBE', 'SHOP',
            'JPM', 'BAC', 'GS', 'V', 'MA'
        ]

    def scan(self) -> List[EarningsSignal]:
        """Execute earnings scan"""

        print("\n" + "="*80)
        print("📊 EARNINGS SCANNER - Pre/Post Earnings Plays")
        print("="*80)

        signals = []

        for symbol in self.universe:
            try:
                signal = self._analyze_earnings_setup(symbol)
                if signal and signal.setup_quality >= 65:
                    signals.append(signal)

            except Exception as e:
                logger.error("earnings_scan_error", symbol=symbol, error=str(e))
                continue

        signals.sort(key=lambda x: x.setup_quality, reverse=True)
        self.signals = signals

        self._display_results(signals[:10])

        return signals

    def _analyze_earnings_setup(self, symbol: str) -> Optional[EarningsSignal]:
        """Analyze earnings play"""

        # Get next earnings date
        earnings_date, days_until = self._get_next_earnings(symbol)

        if not earnings_date or days_until > 14:
            return None  # Only scan within 2 weeks

        # Determine timing
        if days_until >= 0:
            timing = "PRE_EARNINGS"
        else:
            timing = "POST_EARNINGS"

        contract = Stock(symbol, 'SMART', 'USD')
        self.ib.qualifyContracts(contract)

        # Get price data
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

        current_price = bars[-1].close

        # Historical earnings analysis
        historical_move = self._calculate_historical_earnings_move(symbol)
        beat_streak = self._calculate_earnings_beat_streak(symbol)

        # Options analysis
        iv_rank = self._get_iv_rank(symbol)
        iv_premium = self._calculate_iv_premium(symbol, days_until)
        option_volume = self._analyze_option_volume(symbol)
        put_call = self._get_put_call_ratio(symbol)

        # Technical analysis
        df = pd.DataFrame([{'close': b.close, 'high': b.high, 'low': b.low} for b in bars])
        trend = self._determine_pre_earnings_trend(df)
        consolidation = self._assess_consolidation(df)

        # Determine play type and direction
        play_type, direction = self._determine_play_type(
            timing, iv_rank, iv_premium, trend, days_until
        )

        # Options strategy recommendation
        options_strategy, strike, expiration = self._recommend_options_strategy(
            play_type, direction, current_price, iv_rank, days_until
        )

        # Calculate entry/exit
        trade_plan = self._calculate_earnings_trade_plan(
            play_type, direction, current_price, historical_move
        )

        # Quality score
        quality = self._calculate_quality(
            play_type, iv_premium, historical_move, beat_streak,
            consolidation, trade_plan['risk_reward']
        )

        # Warnings
        warnings = []
        if iv_rank > 80:
            warnings.append("⚠️ IV extremely high - risky")
        if beat_streak < 2:
            warnings.append("⚠️ Recent earnings misses")
        if days_until < 2:
            warnings.append("⚠️ Very close to earnings")

        signal = EarningsSignal(
            symbol=symbol,
            earnings_date=earnings_date,
            days_until_earnings=days_until,
            timing=timing,

            play_type=play_type,
            direction=direction,

            historical_move_avg=historical_move,
            last_4_beats=beat_streak,
            whisper_vs_estimate="INLINE",  # Simplified

            iv_rank=iv_rank,
            iv_premium=iv_premium,
            option_volume_ratio=option_volume,
            put_call_ratio=put_call,

            pre_earnings_trend=trend,
            consolidation_quality=consolidation,

            entry_price=trade_plan['entry'],
            stop_loss=trade_plan['stop'],
            profit_target=trade_plan['target'],
            risk_reward=trade_plan['risk_reward'],

            options_strategy=options_strategy,
            strike_recommendation=strike,
            expiration_recommendation=expiration,

            setup_quality=quality,
            confidence=quality,

            reason=trade_plan['reason'],
            warnings=warnings
        )

        return signal

    def _get_next_earnings(self, symbol: str) -> tuple:
        """Get next earnings date (simplified - would use earnings calendar API)"""
        # Placeholder - integrate with earnings calendar
        # For now, return None to skip
        return None, 999

    def _calculate_historical_earnings_move(self, symbol: str) -> float:
        """Calculate average % move after earnings"""
        # Would analyze historical post-earnings moves
        return 8.5  # Placeholder

    def _calculate_earnings_beat_streak(self, symbol: str) -> int:
        """How many of last 4 earnings beat estimates"""
        return 3  # Placeholder

    def _get_iv_rank(self, symbol: str) -> float:
        """Get IV rank (percentile)"""
        return 75.0  # Placeholder

    def _calculate_iv_premium(self, symbol: str, days_until: int) -> float:
        """Calculate IV premium vs normal"""
        # IV typically elevated before earnings
        return 1.3  # 30% premium

    def _analyze_option_volume(self, symbol: str) -> float:
        """Option volume vs average"""
        return 1.5  # Placeholder

    def _get_put_call_ratio(self, symbol: str) -> float:
        """Put/Call ratio"""
        return 0.8  # Placeholder

    def _determine_pre_earnings_trend(self, df: pd.DataFrame) -> str:
        """Determine trend leading into earnings"""
        recent = df.tail(10)
        if recent['close'].iloc[-1] > recent['close'].iloc[0] * 1.03:
            return "UPTREND"
        elif recent['close'].iloc[-1] < recent['close'].iloc[0] * 0.97:
            return "DOWNTREND"
        return "SIDEWAYS"

    def _assess_consolidation(self, df: pd.DataFrame) -> float:
        """Assess consolidation quality (0-100)"""
        recent = df.tail(10)
        range_pct = ((recent['high'].max() - recent['low'].min()) / recent['low'].min()) * 100

        if range_pct < 5:
            return 90
        elif range_pct < 8:
            return 70
        elif range_pct < 12:
            return 50
        return 30

    def _determine_play_type(self, timing: str, iv_rank: float, iv_premium: float,
                             trend: str, days_until: int) -> tuple:
        """Determine play type and direction"""

        # PRE-EARNINGS plays
        if timing == "PRE_EARNINGS":
            if iv_rank > 70 and days_until < 5:
                # High IV before earnings = potential short premium play
                return "IV_CRUSH", "NEUTRAL"
            elif trend == "UPTREND" and days_until > 5:
                return "MOMENTUM", "BULLISH"
            elif trend == "DOWNTREND":
                return "DIRECTIONAL", "BEARISH"
            else:
                return "DIRECTIONAL", "NEUTRAL"

        # POST-EARNINGS plays
        else:
            # After earnings, look for continuation or reversal
            return "MOMENTUM", "BULLISH"  # Simplified

    def _recommend_options_strategy(self, play_type: str, direction: str,
                                    current: float, iv_rank: float, days_until: int) -> tuple:
        """Recommend options strategy"""

        if play_type == "IV_CRUSH":
            # Sell premium before earnings
            return "IRON_CONDOR", current, "THIS_WEEK"

        elif play_type == "MOMENTUM" and direction == "BULLISH":
            # Buy calls
            strike = current * 1.03  # Slightly OTM
            return "LONG_CALL", strike, "2_WEEKS"

        elif play_type == "MOMENTUM" and direction == "BEARISH":
            strike = current * 0.97
            return "LONG_PUT", strike, "2_WEEKS"

        else:
            return "STRADDLE", current, "1_WEEK"

    def _calculate_earnings_trade_plan(self, play_type: str, direction: str,
                                       current: float, historical_move: float) -> Dict:
        """Calculate trade parameters"""

        if direction == "BULLISH":
            entry = current * 1.01
            stop = current * 0.95
            target = current * (1 + historical_move / 100 * 0.7)
            reason = f"Bullish earnings play - expecting {historical_move:.1f}% move"
        elif direction == "BEARISH":
            entry = current * 0.99
            stop = current * 1.05
            target = current * (1 - historical_move / 100 * 0.7)
            reason = f"Bearish earnings play"
        else:
            entry = current
            stop = current * 0.92
            target = current * 1.08
            reason = f"Neutral play - expecting {historical_move:.1f}% move either way"

        risk = abs(entry - stop)
        reward = abs(target - entry)
        risk_reward = reward / risk if risk > 0 else 0

        return {
            'entry': entry,
            'stop': stop,
            'target': target,
            'risk_reward': risk_reward,
            'reason': reason
        }

    def _calculate_quality(self, play_type: str, iv_premium: float, historical_move: float,
                           beat_streak: int, consolidation: float, risk_reward: float) -> float:
        """Calculate setup quality"""

        score = 50

        if play_type == "IV_CRUSH" and iv_premium > 1.2:
            score += 20

        if historical_move > 10:
            score += 15

        score += beat_streak * 5
        score += consolidation * 0.15
        score += min(risk_reward * 8, 10)

        return min(score, 100)

    def _display_results(self, signals: List[EarningsSignal]):
        """Display results"""

        if not signals:
            print("\n❌ No earnings setups found")
            return

        print(f"\n✅ Found {len(signals)} earnings signals")
        print("\n" + "="*80)
        print("TOP EARNINGS PLAYS")
        print("="*80)

        for i, sig in enumerate(signals[:5], 1):
            print(f"\n#{i} - {sig.symbol} - {sig.play_type} ({sig.direction})")
            print(f"   Quality: {sig.setup_quality:.0f}/100")
            print(f"   Earnings: {sig.days_until_earnings} days ({sig.timing})")
            print(f"   Hist Move: {sig.historical_move_avg:.1f}%")
            print(f"   IV Rank: {sig.iv_rank:.0f} (Premium: {sig.iv_premium:.1f}x)")
            print(f"   Beat Streak: {sig.last_4_beats}/4")
            print(f"   Entry: ${sig.entry_price:.2f}")
            print(f"   Target: ${sig.profit_target:.2f}")
            print(f"   Options: {sig.options_strategy} - ${sig.strike_recommendation:.2f} {sig.expiration_recommendation}")
            if sig.warnings:
                for warning in sig.warnings:
                    print(f"   {warning}")
            print(f"   💡 {sig.reason}")

    def get_best_setup(self) -> Optional[EarningsSignal]:
        """Return best setup"""
        if self.signals:
            return self.signals[0]
        return None