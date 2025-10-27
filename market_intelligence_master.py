"""
MASTER MARKET INTELLIGENCE HUB
Dynamic, time-aware, multi-regime analyzer that routes to specialized scanners
Outputs: Market Score (0-100) + Strategy Router + Trade Thesis
"""

from ib_insync import *
import pandas as pd
import numpy as np
from datetime import datetime, time, timedelta
import pytz
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum
import structlog
from collections import Counter
import praw
import feedparser

# Import your config
from config.settings import LIVE_ACCOUNT, PAPER_TRADING, REDDIT_CONFIG, TRADING_SUBREDDITS

logger = structlog.get_logger()


class MarketSession(Enum):
    """Market session periods"""
    PREMARKET = "premarket"        # 4:00 AM - 9:30 AM
    OPEN = "market_open"           # 9:30 AM - 10:00 AM
    MORNING = "morning_session"    # 10:00 AM - 12:00 PM
    LUNCH = "lunch_hour"           # 12:00 PM - 1:00 PM
    AFTERNOON = "afternoon_session"  # 1:00 PM - 3:00 PM
    POWER_HOUR = "power_hour"      # 3:00 PM - 4:00 PM
    AFTERHOURS = "afterhours"      # 4:00 PM - 8:00 PM
    CLOSED = "market_closed"


class MarketRegime(Enum):
    """Market regime classification"""
    EXPLOSIVE_TREND = "explosive_trend"
    STRONG_TREND = "strong_trend"
    GRINDING_TREND = "grinding_trend"
    RANGE_BOUND = "range_bound"
    CHOPPY_VOLATILE = "choppy_volatile"
    BREAKDOWN_SELLING = "breakdown_selling"
    PANIC_SELLING = "panic_selling"
    LOW_VOLUME_DRIFT = "low_volume_drift"


class TradingDay(Enum):
    """Day of week characteristics"""
    MONDAY_REVERSAL = "monday"
    TUESDAY_TREND = "tuesday"
    WEDNESDAY_CONTINUATION = "wednesday"
    THURSDAY_POSITIONING = "thursday"
    FRIDAY_EXPIRATION = "friday"


@dataclass
class MarketConditions:
    """Comprehensive market state"""
    timestamp: datetime
    session: MarketSession
    trading_day: TradingDay
    regime: MarketRegime
    
    # Price action
    spy_price: float
    spy_change_pct: float
    spy_intraday_range_pct: float
    qqq_change_pct: float
    iwm_change_pct: float
    
    # Volume & liquidity
    volume_ratio: float
    volume_profile: str  # "increasing", "decreasing", "stable"
    
    # Volatility
    vix_level: float
    vix_change_pct: float
    realized_volatility: float
    
    # Breadth
    advancers: int
    decliners: int
    new_highs: int
    new_lows: int
    breadth_ratio: float
    
    # Sector rotation
    leading_sectors: List[str]
    lagging_sectors: List[str]
    sector_divergence: float
    
    # Options flow
    put_call_ratio: float
    unusual_options_activity: List[Dict]
    iv_rank_spy: float
    
    # Sentiment
    sentiment_score: float  # 0-100
    sentiment_direction: str
    news_impact: float
    reddit_buzz: List[Tuple[str, int]]
    
    # Technical
    spy_vs_ma20: float
    spy_vs_ma50: float
    spy_vs_vwap: float
    support_levels: List[float]
    resistance_levels: List[float]
    
    # Scores
    trend_strength: float  # 0-100
    opportunity_score: float  # 0-100
    risk_score: float  # 0-100
    
    # Routing
    recommended_scanner: str
    confidence: float


@dataclass
class OptionsFlowSignal:
    """Unusual options activity signal"""
    symbol: str
    timestamp: datetime
    option_type: str  # "call" or "put"
    strike: float
    expiry: str
    premium: float
    volume: int
    open_interest: int
    volume_oi_ratio: float
    unusual_score: float  # 0-100
    implied_move: float
    bias: str  # "bullish", "bearish", "neutral"


class MasterIntelligenceHub:
    """
    Central intelligence system that:
    1. Determines current market state
    2. Scores opportunity quality (0-100)
    3. Routes to appropriate strategy scanner
    4. Outputs actionable thesis
    """
    
    def __init__(self, use_gateway=False, use_paper=False):
        self.ib = IB()
        self.use_gateway = use_gateway
        self.use_paper = use_paper
        
        # State tracking
        self.current_conditions: Optional[MarketConditions] = None
        self.last_update = None
        self.intraday_data = {}
        
        # Session timing (ET)
        self.et_tz = pytz.timezone('America/New_York')
        
    def connect(self):
        """Connect to Interactive Brokers"""
        if self.use_paper:
            config = PAPER_TRADING.copy()
        else:
            config = LIVE_ACCOUNT.copy()
        
        if self.use_gateway:
            config['port'] = 4002 if self.use_paper else 4001
        
        self.ib.connect(
            host=config['host'],
            port=config['port'],
            clientId=config['client_id']
        )
        
        self.ib.reqMarketDataType(1)  # Live data
        logger.info("connected_to_ib", paper=self.use_paper, gateway=self.use_gateway)
    
    def get_current_session(self) -> MarketSession:
        """Determine current market session"""
        now = datetime.now(self.et_tz)
        hour = now.hour
        minute = now.minute
        current_time = hour + minute / 60
        
        if 4 <= current_time < 9.5:
            return MarketSession.PREMARKET
        elif 9.5 <= current_time < 10:
            return MarketSession.OPEN
        elif 10 <= current_time < 12:
            return MarketSession.MORNING
        elif 12 <= current_time < 13:
            return MarketSession.LUNCH
        elif 13 <= current_time < 15:
            return MarketSession.AFTERNOON
        elif 15 <= current_time < 16:
            return MarketSession.POWER_HOUR
        elif 16 <= current_time < 20:
            return MarketSession.AFTERHOURS
        else:
            return MarketSession.CLOSED
    
    def get_trading_day_type(self) -> TradingDay:
        """Determine day of week characteristics"""
        now = datetime.now(self.et_tz)
        weekday = now.weekday()
        
        day_map = {
            0: TradingDay.MONDAY_REVERSAL,
            1: TradingDay.TUESDAY_TREND,
            2: TradingDay.WEDNESDAY_CONTINUATION,
            3: TradingDay.THURSDAY_POSITIONING,
            4: TradingDay.FRIDAY_EXPIRATION
        }
        
        return day_map.get(weekday, TradingDay.WEDNESDAY_CONTINUATION)
    
    def analyze_price_action(self) -> Dict:
        """Comprehensive price action analysis"""
        try:
            indices = {
                'SPY': Stock('SPY', 'SMART', 'USD'),
                'QQQ': Stock('QQQ', 'SMART', 'USD'),
                'IWM': Stock('IWM', 'SMART', 'USD')
            }
            
            results = {}
            
            for symbol, contract in indices.items():
                self.ib.qualifyContracts(contract)
                
                # Get historical data
                bars = self.ib.reqHistoricalData(
                    contract,
                    endDateTime='',
                    durationStr='5 D',
                    barSizeSetting='1 day',
                    whatToShow='TRADES',
                    useRTH=True
                )
                
                self.ib.sleep(0.3)
                
                # Get current price
                self.ib.reqMktData(contract)
                self.ib.sleep(0.5)
                ticker = self.ib.ticker(contract)
                
                if ticker.last:
                    current = ticker.last
                elif ticker.bid and ticker.ask:
                    current = (ticker.bid + ticker.ask) / 2
                else:
                    continue
                
                prev_close = bars[-1].close if bars else current
                day_open = bars[-1].open if bars else current
                day_high = bars[-1].high if bars else current
                day_low = bars[-1].low if bars else current
                
                change_pct = ((current - prev_close) / prev_close) * 100
                intraday_range = ((day_high - day_low) / day_low) * 100
                
                # Volume analysis
                if bars and len(bars) >= 5:
                    avg_volume = np.mean([b.volume for b in bars[:-1]])
                    current_volume = bars[-1].volume
                    volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1.0
                else:
                    volume_ratio = 1.0
                
                results[symbol] = {
                    'price': current,
                    'prev_close': prev_close,
                    'change_pct': change_pct,
                    'intraday_range_pct': intraday_range,
                    'volume_ratio': volume_ratio,
                    'day_high': day_high,
                    'day_low': day_low
                }
            
            return results
            
        except Exception as e:
            logger.error("price_action_error", error=str(e))
            return {}
    
    def analyze_vix(self) -> Dict:
        """VIX and volatility analysis"""
        try:
            vix = Index('VIX', 'CBOE')
            self.ib.qualifyContracts(vix)
            
            bars = self.ib.reqHistoricalData(
                vix,
                endDateTime='',
                durationStr='5 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(0.5)
            
            self.ib.reqMktData(vix)
            self.ib.sleep(0.5)
            ticker = self.ib.ticker(vix)
            
            current_vix = ticker.last if ticker.last else (ticker.bid + ticker.ask) / 2 if ticker.bid and ticker.ask else 20
            prev_vix = bars[-1].close if bars else current_vix
            
            vix_change_pct = ((current_vix - prev_vix) / prev_vix) * 100
            
            return {
                'current_vix': current_vix,
                'prev_vix': prev_vix,
                'vix_change_pct': vix_change_pct
            }
            
        except Exception as e:
            logger.error("vix_analysis_error", error=str(e))
            return {'current_vix': 20, 'vix_change_pct': 0}
    
    def analyze_sector_rotation(self) -> Dict:
        """Sector rotation and leadership"""
        try:
            sectors = {
                'XLK': 'Technology',
                'XLF': 'Financials',
                'XLE': 'Energy',
                'XLV': 'Healthcare',
                'XLI': 'Industrials',
                'XLY': 'Consumer Discretionary',
                'XLP': 'Consumer Staples',
                'XLB': 'Materials',
                'XLU': 'Utilities',
                'XLRE': 'Real Estate',
                'XLC': 'Communication'
            }
            
            sector_performance = []
            
            for symbol, name in sectors.items():
                try:
                    contract = Stock(symbol, 'SMART', 'USD')
                    self.ib.qualifyContracts(contract)
                    
                    bars = self.ib.reqHistoricalData(
                        contract,
                        endDateTime='',
                        durationStr='2 D',
                        barSizeSetting='1 day',
                        whatToShow='TRADES',
                        useRTH=True
                    )
                    
                    self.ib.sleep(0.3)
                    
                    if not bars or len(bars) < 2:
                        continue
                    
                    prev_close = bars[-1].close
                    
                    self.ib.reqMktData(contract)
                    self.ib.sleep(0.3)
                    ticker = self.ib.ticker(contract)
                    
                    current = ticker.last if ticker.last else (ticker.bid + ticker.ask) / 2 if ticker.bid and ticker.ask else prev_close
                    
                    change_pct = ((current - prev_close) / prev_close) * 100
                    
                    sector_performance.append({
                        'symbol': symbol,
                        'name': name,
                        'change_pct': change_pct
                    })
                    
                except Exception as e:
                    continue
            
            if not sector_performance:
                return {}
            
            sector_performance.sort(key=lambda x: x['change_pct'], reverse=True)
            
            leaders = [s['name'] for s in sector_performance[:3]]
            laggards = [s['name'] for s in sector_performance[-3:]]
            
            # Calculate divergence (spread between best and worst)
            divergence = sector_performance[0]['change_pct'] - sector_performance[-1]['change_pct']
            
            return {
                'leaders': leaders,
                'laggards': laggards,
                'divergence': divergence,
                'all_sectors': sector_performance
            }
            
        except Exception as e:
            logger.error("sector_rotation_error", error=str(e))
            return {}
    
    def scan_unusual_options_activity(self) -> List[OptionsFlowSignal]:
        """
        Detect unusual options activity
        (Simplified - in production you'd use options data feed)
        """
        # This requires a premium data feed in reality
        # For now, return placeholder structure
        return []
    
    def analyze_sentiment(self) -> Dict:
        """Multi-source sentiment analysis"""
        try:
            # Reddit sentiment
            reddit_data = self._get_reddit_sentiment_fast()
            
            # News sentiment
            news_data = self._get_news_sentiment()
            
            # Combine
            if reddit_data and news_data:
                combined_score = (reddit_data['sentiment_score'] * 0.4 + 
                                news_data['sentiment_score'] * 0.6)
            elif reddit_data:
                combined_score = reddit_data['sentiment_score']
            elif news_data:
                combined_score = news_data['sentiment_score']
            else:
                combined_score = 50
            
            if combined_score > 60:
                direction = 'BULLISH'
            elif combined_score < 40:
                direction = 'BEARISH'
            else:
                direction = 'NEUTRAL'
            
            return {
                'sentiment_score': combined_score,
                'direction': direction,
                'reddit_buzz': reddit_data['top_tickers'][:10] if reddit_data else [],
                'news_impact': news_data['impact_score'] if news_data else 50
            }
            
        except Exception as e:
            logger.error("sentiment_analysis_error", error=str(e))
            return {
                'sentiment_score': 50,
                'direction': 'NEUTRAL',
                'reddit_buzz': [],
                'news_impact': 50
            }
    
    def _get_reddit_sentiment_fast(self) -> Optional[Dict]:
        """Quick Reddit scan (25 comments per sub)"""
        try:
            reddit = praw.Reddit(
                client_id=REDDIT_CONFIG['client_id'],
                client_secret=REDDIT_CONFIG['client_secret'],
                user_agent=REDDIT_CONFIG['user_agent']
            )
            
            all_comments = []
            tickers = []
            bullish_count = 0
            bearish_count = 0
            
            for sub_name in TRADING_SUBREDDITS[:5]:  # Only top 5 subs for speed
                try:
                    subreddit = reddit.subreddit(sub_name)
                    for submission in subreddit.hot(limit=5):
                        submission.comments.replace_more(limit=0)
                        for comment in submission.comments.list()[:25]:
                            if hasattr(comment, 'body'):
                                all_comments.append(comment.body)
                except:
                    continue
            
            # Analyze sentiment
            for comment in all_comments:
                lower = comment.lower()
                if any(w in lower for w in ['calls', 'bullish', 'moon', 'rocket', 'buy']):
                    bullish_count += 1
                if any(w in lower for w in ['puts', 'bearish', 'dump', 'crash', 'short']):
                    bearish_count += 1
                
                # Extract tickers
                words = comment.split()
                for word in words:
                    if word.startswith('$') and 2 <= len(word[1:]) <= 5:
                        tickers.append(word[1:].upper())
            
            ticker_counts = Counter(tickers).most_common(20)
            
            total = bullish_count + bearish_count
            sentiment_score = (bullish_count / total * 100) if total > 0 else 50
            
            return {
                'sentiment_score': sentiment_score,
                'top_tickers': ticker_counts
            }
            
        except:
            return None
    
    def _get_news_sentiment(self) -> Optional[Dict]:
        """Fast news sentiment scan"""
        try:
            feeds = {
                'Yahoo': 'https://finance.yahoo.com/news/rssindex',
                'MarketWatch': 'https://www.marketwatch.com/rss/topstories'
            }
            
            articles = []
            for source, url in feeds.items():
                try:
                    feed = feedparser.parse(url)
                    for entry in feed.entries[:3]:
                        title = entry.get('title', '')
                        sentiment = self._simple_sentiment(title)
                        articles.append(sentiment)
                except:
                    continue
            
            if not articles:
                return None
            
            bullish = sum(1 for s in articles if s == 'BULLISH')
            total = len(articles)
            sentiment_score = (bullish / total * 100) if total > 0 else 50
            
            return {
                'sentiment_score': sentiment_score,
                'impact_score': 60 if len(articles) > 5 else 40
            }
            
        except:
            return None
    
    def _simple_sentiment(self, text: str) -> str:
        """Quick sentiment classification"""
        lower = text.lower()
        bullish = sum(1 for w in ['rally', 'surge', 'gain', 'bull', 'high'] if w in lower)
        bearish = sum(1 for w in ['fall', 'drop', 'bear', 'down', 'crash'] if w in lower)
        
        if bullish > bearish:
            return 'BULLISH'
        elif bearish > bullish:
            return 'BEARISH'
        return 'NEUTRAL'
    
    def classify_market_regime(self, conditions: Dict) -> MarketRegime:
        """Classify current market regime"""
        
        spy_data = conditions.get('price_action', {}).get('SPY', {})
        vix_data = conditions.get('vix', {})
        sector_data = conditions.get('sectors', {})
        
        spy_change = spy_data.get('change_pct', 0)
        vix_level = vix_data.get('current_vix', 20)
        volume_ratio = spy_data.get('volume_ratio', 1.0)
        sector_divergence = sector_data.get('divergence', 0)
        
        # Classification logic
        if abs(spy_change) > 2 and volume_ratio > 2:
            if spy_change > 0:
                return MarketRegime.EXPLOSIVE_TREND
            else:
                return MarketRegime.PANIC_SELLING
        
        elif abs(spy_change) > 1 and volume_ratio > 1.3:
            if spy_change > 0:
                return MarketRegime.STRONG_TREND
            else:
                return MarketRegime.BREAKDOWN_SELLING
        
        elif abs(spy_change) > 0.5 and volume_ratio > 1.1:
            return MarketRegime.GRINDING_TREND
        
        elif vix_level > 25 and abs(spy_change) < 0.5:
            return MarketRegime.CHOPPY_VOLATILE
        
        elif volume_ratio < 0.8:
            return MarketRegime.LOW_VOLUME_DRIFT
        
        else:
            return MarketRegime.RANGE_BOUND
    
    def calculate_opportunity_score(self, regime: MarketRegime, session: MarketSession, 
                                    vix: float, volume_ratio: float, sentiment: str) -> float:
        """Calculate 0-100 opportunity score"""
        
        score = 50  # Base
        
        # Regime scoring
        regime_scores = {
            MarketRegime.EXPLOSIVE_TREND: 95,
            MarketRegime.STRONG_TREND: 85,
            MarketRegime.GRINDING_TREND: 70,
            MarketRegime.BREAKDOWN_SELLING: 75,
            MarketRegime.RANGE_BOUND: 40,
            MarketRegime.CHOPPY_VOLATILE: 30,
            MarketRegime.PANIC_SELLING: 50,
            MarketRegime.LOW_VOLUME_DRIFT: 25
        }
        
        score = regime_scores.get(regime, 50)
        
        # Session adjustments
        if session == MarketSession.OPEN:
            score += 15  # High opportunity at open
        elif session == MarketSession.POWER_HOUR:
            score += 10
        elif session == MarketSession.LUNCH:
            score -= 15  # Low opportunity at lunch
        
        # Volume adjustment
        if volume_ratio > 1.5:
            score += 10
        elif volume_ratio < 0.8:
            score -= 10
        
        # VIX adjustment
        if 15 < vix < 25:
            score += 5  # Optimal volatility
        elif vix > 35:
            score -= 10  # Too volatile
        
        return max(0, min(100, score))
    
    def route_to_scanner(self, conditions: MarketConditions) -> str:
        """Determine which specialized scanner to use"""
        
        regime = conditions.regime
        session = conditions.session
        spy_change = conditions.spy_change_pct
        
        # Pre-market
        if session == MarketSession.PREMARKET:
            if abs(spy_change) > 0.5:
                return "gap_scanner"
            return "earnings_scanner"
        
        # Market open
        elif session == MarketSession.OPEN:
            if conditions.volume_ratio > 1.5:
                return "momentum_scanner"
            return "breakout_scanner"
        
        # Regime-based routing
        elif regime == MarketRegime.EXPLOSIVE_TREND:
            return "momentum_scanner"
        
        elif regime == MarketRegime.STRONG_TREND:
            if conditions.trading_day == TradingDay.FRIDAY_EXPIRATION:
                return "options_flow_scanner"
            return "breakout_scanner"
        
        elif regime == MarketRegime.GRINDING_TREND:
            return "breakout_scanner"
        
        elif regime == MarketRegime.RANGE_BOUND:
            return "mean_reversion_scanner"
        
        elif regime == MarketRegime.CHOPPY_VOLATILE:
            return "intraday_volatility_scanner"
        
        elif regime in [MarketRegime.BREAKDOWN_SELLING, MarketRegime.PANIC_SELLING]:
            return "mean_reversion_scanner"
        
        else:
            return "earnings_scanner"
    
    def analyze(self) -> MarketConditions:
        """
        MASTER ANALYSIS
        Returns comprehensive market conditions with routing decision
        """
        
        print("\n" + "="*80)
        print("🧠 MASTER MARKET INTELLIGENCE HUB")
        print("="*80)
        
        self.connect()
        
        # Determine context
        session = self.get_current_session()
        trading_day = self.get_trading_day_type()
        now = datetime.now(self.et_tz)
        
        print(f"\n⏰ Time: {now.strftime('%Y-%m-%d %I:%M %p %Z')}")
        print(f"📅 Session: {session.value.upper()}")
        print(f"🗓️  Day: {trading_day.value.upper()}")
        
        # Gather data
        print("\n📊 Analyzing market data...")
        price_data = self.analyze_price_action()
        vix_data = self.analyze_vix()
        sector_data = self.analyze_sector_rotation()
        sentiment_data = self.analyze_sentiment()
        
        # Build conditions dict
        conditions_dict = {
            'price_action': price_data,
            'vix': vix_data,
            'sectors': sector_data,
            'sentiment': sentiment_data
        }
        
        # Classify regime
        regime = self.classify_market_regime(conditions_dict)
        print(f"\n🎯 Market Regime: {regime.value.upper()}")
        
        # Extract metrics
        spy_data = price_data.get('SPY', {})
        
        # Calculate scores
        opportunity_score = self.calculate_opportunity_score(
            regime, session,
            vix_data.get('current_vix', 20),
            spy_data.get('volume_ratio', 1.0),
            sentiment_data.get('direction', 'NEUTRAL')
        )
        
        trend_strength = min(abs(spy_data.get('change_pct', 0)) * 30 + 
                           spy_data.get('volume_ratio', 1) * 20, 100)
        
        risk_score = (vix_data.get('current_vix', 20) / 40 * 100)
        
        # Build conditions object
        conditions = MarketConditions(
            timestamp=now,
            session=session,
            trading_day=trading_day,
            regime=regime,
            
            spy_price=spy_data.get('price', 0),
            spy_change_pct=spy_data.get('change_pct', 0),
            spy_intraday_range_pct=spy_data.get('intraday_range_pct', 0),
            qqq_change_pct=price_data.get('QQQ', {}).get('change_pct', 0),
            iwm_change_pct=price_data.get('IWM', {}).get('change_pct', 0),
            
            volume_ratio=spy_data.get('volume_ratio', 1.0),
            volume_profile="increasing" if spy_data.get('volume_ratio', 1) > 1.2 else "stable",
            
            vix_level=vix_data.get('current_vix', 20),
            vix_change_pct=vix_data.get('vix_change_pct', 0),
            realized_volatility=spy_data.get('intraday_range_pct', 0),
            
            advancers=0,  # Would need real data
            decliners=0,
            new_highs=0,
            new_lows=0,
            breadth_ratio=1.0,
            
            leading_sectors=sector_data.get('leaders', []),
            lagging_sectors=sector_data.get('laggards', []),
            sector_divergence=sector_data.get('divergence', 0),
            
            put_call_ratio=1.0,
            unusual_options_activity=[],
            iv_rank_spy=50,
            
            sentiment_score=sentiment_data.get('sentiment_score', 50),
            sentiment_direction=sentiment_data.get('direction', 'NEUTRAL'),
            news_impact=sentiment_data.get('news_impact', 50),
            reddit_buzz=sentiment_data.get('reddit_buzz', []),
            
            spy_vs_ma20=0,
            spy_vs_ma50=0,
            spy_vs_vwap=0,
            support_levels=[],
            resistance_levels=[],
            
            trend_strength=trend_strength,
            opportunity_score=opportunity_score,
            risk_score=risk_score,
            
            recommended_scanner="",
            confidence=0
        )
        
        # Route to scanner
        scanner = self.route_to_scanner(conditions)
        conditions.recommended_scanner = scanner
        conditions.confidence = opportunity_score
        
        # Display results
        print("\n" + "="*80)
        print("📈 MARKET ASSESSMENT")
        print("="*80)
        print(f"SPY: ${conditions.spy_price:.2f} ({conditions.spy_change_pct:+.2f}%)")
        print(f"QQQ: {conditions.qqq_change_pct:+.2f}%  |  IWM: {conditions.iwm_change_pct:+.2f}%")
        print(f"VIX: {conditions.vix_level:.2f} ({conditions.vix_change_pct:+.2f}%)")
        print(f"Volume Ratio: {conditions.volume_ratio:.2f}x")
        
        if conditions.leading_sectors:
            print(f"\n🔥 Leading Sectors: {', '.join(conditions.leading_sectors[:3])}")
        
        print(f"\n💭 Sentiment: {conditions.sentiment_direction} ({conditions.sentiment_score:.0f}/100)")
        
        if conditions.reddit_buzz:
            print(f"🔥 Reddit Buzz: {', '.join([f'${t[0]}' for t in conditions.reddit_buzz[:5]])}")
        
        print("\n" + "="*80)
        print("🎯 SCORES")
        print("="*80)
        print(f"Opportunity Score: {conditions.opportunity_score:.0f}/100")
        print(f"Trend Strength: {conditions.trend_strength:.0f}/100")
        print(f"Risk Score: {conditions.risk_score:.0f}/100")
        
        print("\n" + "="*80)
        print("🚀 ROUTING DECISION")
        print("="*80)
        print(f"Recommended Scanner: {scanner.upper()}")
        print(f"Confidence: {conditions.confidence:.0f}/100")
        
        self.ib.disconnect()
        self.current_conditions = conditions
        
        return conditions


if __name__ == "__main__":
    hub = MasterIntelligenceHub(use_gateway=False, use_paper=True)
    conditions = hub.analyze()
    
    print(f"\n✅ Analysis complete - Route to: {conditions.recommended_scanner}")