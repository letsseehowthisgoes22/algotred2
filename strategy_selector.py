print("🧠 Strategy Selector - Analyzing Market Conditions...\n")

from ib_insync import *
from config.settings import LIVE_ACCOUNT
from strategies.pre_earnings_volatility import PreEarningsVolatility
from strategies.technical_breakout import TechnicalBreakout
from strategies.options_flow import OptionsFlow
from strategies.statistical_arbitrage import StatisticalArbitrage
import pandas as pd
from datetime import datetime, time
import structlog

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer()
    ]
)

logger = structlog.get_logger()

class StrategySelector:
    """
    The Brain: Analyzes market conditions and recommends which strategy to use
    
    Considers:
    - Market regime (trending/choppy)
    - VIX level (fear gauge)
    - Time of day
    - Sector rotation
    - Volume profile
    - Your historical performance
    """
    
    def __init__(self):
        self.ib = IB()
        self.strategies = {}
        
    def connect(self):
        """Connect to IBKR"""
        self.ib.connect(
            host=LIVE_ACCOUNT['host'],
            port=LIVE_ACCOUNT['port'],
            clientId=LIVE_ACCOUNT['client_id']
        )
        print("✅ Connected to IBKR\n")
        
        # Initialize all strategies
        self.strategies = {
            'pre_earnings': PreEarningsVolatility(self.ib),
            'technical_breakout': TechnicalBreakout(self.ib),
            'options_flow': OptionsFlow(self.ib),
            'stat_arb': StatisticalArbitrage(self.ib)
        }
    
    def get_market_regime(self):
        """
        Determine current market regime
        Returns: dict with regime analysis
        """
        try:
            # Get SPY data
            spy = Stock('SPY', 'SMART', 'USD')
            self.ib.qualifyContracts(spy)
            
            bars = self.ib.reqHistoricalData(
                spy,
                endDateTime='',
                durationStr='30 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars:
                return None
            
            df = pd.DataFrame([{
                'date': bar.date,
                'close': bar.close,
                'high': bar.high,
                'low': bar.low,
                'volume': bar.volume
            } for bar in bars])
            
            # Calculate indicators
            df['ma10'] = df['close'].rolling(10).mean()
            df['ma20'] = df['close'].rolling(20).mean()
            df['atr'] = (df['high'] - df['low']).rolling(14).mean()
            
            current_price = df.iloc[-1]['close']
            ma10 = df.iloc[-1]['ma10']
            ma20 = df.iloc[-1]['ma20']
            atr = df.iloc[-1]['atr']
            
            # Calculate daily returns for volatility
            df['returns'] = df['close'].pct_change()
            volatility = df['returns'].std() * 100
            
            # Determine regime
            if current_price > ma10 and ma10 > ma20:
                trend = 'UPTREND'
            elif current_price < ma10 and ma10 < ma20:
                trend = 'DOWNTREND'
            else:
                trend = 'SIDEWAYS'
            
            # Volatility assessment
            if volatility > 1.5:
                vol_regime = 'HIGH'
            elif volatility > 0.8:
                vol_regime = 'MEDIUM'
            else:
                vol_regime = 'LOW'
            
            return {
                'trend': trend,
                'volatility': vol_regime,
                'volatility_pct': round(volatility, 2),
                'current_price': current_price,
                'ma10': ma10,
                'ma20': ma20,
                'atr': atr
            }
            
        except Exception as e:
            logger.error("market_regime_error", error=str(e))
            return None
    
    def get_vix_level(self):
        """Get current VIX (fear gauge)"""
        try:
            vix = Index('VIX', 'CBOE')
            self.ib.qualifyContracts(vix)
            
            self.ib.reqMktData(vix)
            self.ib.sleep(1)
            ticker = self.ib.ticker(vix)
            
            if ticker.last:
                vix_level = ticker.last
            elif ticker.bid and ticker.ask:
                vix_level = (ticker.bid + ticker.ask) / 2
            else:
                return None
            
            # Categorize VIX
            if vix_level < 15:
                vix_category = 'LOW'
                market_mood = 'COMPLACENT'
            elif vix_level < 20:
                vix_category = 'NORMAL'
                market_mood = 'BALANCED'
            elif vix_level < 30:
                vix_category = 'ELEVATED'
                market_mood = 'NERVOUS'
            else:
                vix_category = 'HIGH'
                market_mood = 'FEARFUL'
            
            return {
                'level': vix_level,
                'category': vix_category,
                'market_mood': market_mood
            }
            
        except Exception as e:
            logger.error("vix_error", error=str(e))
            return None
    
    def get_sector_rotation(self, sectors=['XLK', 'XLF', 'XLE', 'XLV', 'XLI']):
        """
        Check which sectors are showing strength
        Returns: list of sectors ranked by performance
        """
        try:
            sector_performance = []
            
            for sector in sectors:
                contract = Stock(sector, 'SMART', 'USD')
                self.ib.qualifyContracts(contract)
                
                # Get 5-day performance
                bars = self.ib.reqHistoricalData(
                    contract,
                    endDateTime='',
                    durationStr='5 D',
                    barSizeSetting='1 day',
                    whatToShow='TRADES',
                    useRTH=True
                )
                
                self.ib.sleep(0.5)
                
                if bars and len(bars) >= 2:
                    start_price = bars[0].close
                    end_price = bars[-1].close
                    performance = ((end_price - start_price) / start_price) * 100
                    
                    sector_performance.append({
                        'sector': sector,
                        'performance': round(performance, 2)
                    })
            
            # Sort by performance
            sector_performance.sort(key=lambda x: x['performance'], reverse=True)
            
            return sector_performance
            
        except Exception as e:
            logger.error("sector_rotation_error", error=str(e))
            return []
    
    def get_time_of_day_factor(self):
        """Determine optimal strategy based on time of day"""
        now = datetime.now().time()
        
        market_open = time(9, 30)
        first_hour_end = time(10, 30)
        midday_start = time(11, 0)
        midday_end = time(14, 30)
        power_hour = time(15, 0)
        market_close = time(16, 0)
        
        if market_open <= now <= first_hour_end:
            return {
                'period': 'FIRST_HOUR',
                'preferred_strategy': 'Momentum/Scalp',
                'description': 'High volatility, momentum trades work best'
            }
        elif midday_start <= now <= midday_end:
            return {
                'period': 'MIDDAY',
                'preferred_strategy': 'Swing/Pre-Earnings',
                'description': 'Lower volatility, better for swing setups'
            }
        elif power_hour <= now <= market_close:
            return {
                'period': 'POWER_HOUR',
                'preferred_strategy': 'Momentum/Mean Reversion',
                'description': 'EOD momentum or reversals'
            }
        else:
            return {
                'period': 'PRE_MARKET',
                'preferred_strategy': 'Analysis/Planning',
                'description': 'Plan your trades'
            }
    
    def score_strategies(self, market_regime, vix, sectors, time_factor):
        """
        Score each strategy based on current conditions
        Returns: dict with strategy scores and recommendations
        """
        scores = {}
        
        # Strategy 1: Pre-Earnings Volatility
        pre_earn_score = 50
        
        if vix['category'] in ['NORMAL', 'ELEVATED']:
            pre_earn_score += 20  # Good IV environment
        if market_regime['trend'] == 'UPTREND':
            pre_earn_score += 15  # Risk-on environment
        if sectors and sectors[0]['sector'] == 'XLK' and sectors[0]['performance'] > 0:
            pre_earn_score += 15  # Tech sector hot
        if time_factor['period'] in ['MIDDAY', 'PRE_MARKET']:
            pre_earn_score += 10  # Good time for swing trades
        
        scores['pre_earnings'] = {
            'name': 'Pre-Earnings Volatility',
            'score': min(100, pre_earn_score),
            'why': self._explain_score('pre_earnings', market_regime, vix, time_factor)
        }
        
        # Strategy 2: Technical Breakout
        breakout_score = 50
        
        if market_regime['trend'] == 'UPTREND':
            breakout_score += 25  # Breakouts work in uptrends
        if market_regime['volatility'] == 'MEDIUM':
            breakout_score += 15  # Not too choppy
        if vix['category'] in ['LOW', 'NORMAL']:
            breakout_score += 10  # Calm markets = clean breakouts
        if time_factor['period'] == 'FIRST_HOUR':
            breakout_score += 10  # Morning momentum
        
        scores['technical_breakout'] = {
            'name': 'Technical Breakout',
            'score': min(100, breakout_score),
            'why': self._explain_score('technical_breakout', market_regime, vix, time_factor)
        }
        
        # Strategy 3: Options Flow
        flow_score = 50
        
        if market_regime['volatility'] in ['MEDIUM', 'HIGH']:
            flow_score += 20  # Active options market
        if vix['category'] == 'ELEVATED':
            flow_score += 15  # High IV = more flow
        if time_factor['period'] == 'FIRST_HOUR':
            flow_score += 15  # Most flow in morning
        
        scores['options_flow'] = {
            'name': 'Options Flow',
            'score': min(100, flow_score),
            'why': self._explain_score('options_flow', market_regime, vix, time_factor)
        }
        
        # Strategy 4: Statistical Arbitrage
        stat_arb_score = 50
        
        if market_regime['trend'] == 'SIDEWAYS':
            stat_arb_score += 25  # Mean reversion works sideways
        if market_regime['volatility'] == 'HIGH':
            stat_arb_score += 20  # Oversold/overbought extremes
        if vix['category'] in ['ELEVATED', 'HIGH']:
            stat_arb_score += 15  # Fear = reversals
        
        scores['stat_arb'] = {
            'name': 'Statistical Arbitrage',
            'score': min(100, stat_arb_score),
            'why': self._explain_score('stat_arb', market_regime, vix, time_factor)
        }
        
        return scores
    
    def _explain_score(self, strategy, market_regime, vix, time_factor):
        """Generate explanation for strategy score"""
        explanations = {
            'pre_earnings': f"VIX {vix['category']}, {market_regime['trend']} trend, {time_factor['period']}",
            'technical_breakout': f"{market_regime['trend']} with {market_regime['volatility']} volatility",
            'options_flow': f"{market_regime['volatility']} volatility, {time_factor['period']}",
            'stat_arb': f"{market_regime['trend']} market, VIX {vix['category']}"
        }
        return explanations.get(strategy, '')
    
    def get_recommendation(self):
        """
        Main function: Analyze everything and recommend strategy
        """
        print("="*60)
        print("🧠 STRATEGY SELECTOR ANALYSIS")
        print("="*60)
        
        # Gather all market data
        print("\n📊 Analyzing Market Conditions...\n")
        
        market_regime = self.get_market_regime()
        vix = self.get_vix_level()
        sectors = self.get_sector_rotation()
        time_factor = self.get_time_of_day_factor()
        
        if not market_regime or not vix:
            print("❌ Unable to analyze market conditions")
            return None
        
        # Display conditions
        print("Market Regime:")
        print(f"  Trend: {market_regime['trend']}")
        print(f"  Volatility: {market_regime['volatility']} ({market_regime['volatility_pct']}%)")
        print(f"  SPY: ${market_regime['current_price']:.2f}")
        
        print(f"\nVIX:")
        print(f"  Level: {vix['level']:.2f} ({vix['category']})")
        print(f"  Market Mood: {vix['market_mood']}")
        
        print(f"\nTime:")
        print(f"  Period: {time_factor['period']}")
        print(f"  {time_factor['description']}")
        
        if sectors:
            print(f"\nTop Performing Sectors:")
            for sector in sectors[:3]:
                emoji = "🟢" if sector['performance'] > 0 else "🔴"
                print(f"  {emoji} {sector['sector']}: {sector['performance']:+.2f}%")
        
        # Score strategies
        print("\n" + "="*60)
        print("📈 STRATEGY SCORES")
        print("="*60)
        
        scores = self.score_strategies(market_regime, vix, sectors, time_factor)
        
        # Sort by score
        sorted_strategies = sorted(scores.items(), key=lambda x: x[1]['score'], reverse=True)
        
        for strategy_id, details in sorted_strategies:
            score_bar = "█" * int(details['score'] / 5)
            print(f"\n{details['name']}: {details['score']}/100")
            print(f"  [{score_bar}]")
            print(f"  Why: {details['why']}")
        
        # Make recommendation
        best_strategy = sorted_strategies[0]
        second_best = sorted_strategies[1]
        
        print("\n" + "="*60)
        print("🎯 RECOMMENDATION")
        print("="*60)
        print(f"\n**PRIMARY:** {best_strategy[1]['name']} (Score: {best_strategy[1]['score']}/100)")
        print(f"  {best_strategy[1]['why']}")
        
        print(f"\n**ALTERNATIVE:** {second_best[1]['name']} (Score: {second_best[1]['score']}/100)")
        print(f"  {second_best[1]['why']}")
        
        # Strategies to avoid
        worst_strategy = sorted_strategies[-1]
        if worst_strategy[1]['score'] < 50:
            print(f"\n**AVOID:** {worst_strategy[1]['name']} (Score: {worst_strategy[1]['score']}/100)")
            print(f"  Current conditions not favorable")
        
        print("\n" + "="*60)
        
        return {
            'recommended': best_strategy[0],
            'alternative': second_best[0],
            'scores': scores,
            'market_conditions': {
                'regime': market_regime,
                'vix': vix,
                'sectors': sectors,
                'time': time_factor
            }
        }
    
    def run(self):
        """Main entry point"""
        try:
            self.connect()
            recommendation = self.get_recommendation()
            return recommendation
            
        except Exception as e:
            print(f"\n❌ Error: {e}")
            logger.error("selector_error", error=str(e))
        finally:
            if self.ib.isConnected():
                self.ib.disconnect()
            print("\n✅ Analysis complete")

if __name__ == "__main__":
    selector = StrategySelector()
    selector.run()