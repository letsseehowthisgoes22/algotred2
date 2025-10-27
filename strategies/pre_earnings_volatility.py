from ib_insync import *
import pandas as pd
from datetime import datetime, timedelta
import structlog

logger = structlog.get_logger()

class PreEarningsVolatility:
    """
    Strategy: Pre-Earnings Volatility Expansion
    
    Entry Criteria:
    - 7-15 days before earnings
    - IV Rank > 70th percentile (elevated volatility)
    - Stock in uptrend (above 20MA and 50MA)
    - Sector showing strength
    - Volume above average
    
    Exit:
    - Day before earnings (sell the anticipation)
    - OR 50% profit
    - OR 50% stop loss
    """
    
    def __init__(self, ib):
        self.ib = ib
        self.name = "Pre-Earnings Volatility"
        self.min_iv_rank = 70
        self.min_days_to_earnings = 7
        self.max_days_to_earnings = 15
        
    def get_earnings_date(self, symbol):
        """
        Get next earnings date for a symbol
        Returns: datetime object or None
        """
        # This would typically use earnings calendar API
        # For now, we'll use a placeholder
        # In production, integrate with actual earnings calendar
        
        # Placeholder: You'll replace this with actual earnings data
        earnings_calendar = {
            'NVDA': datetime(2024, 11, 20),
            'AAPL': datetime(2024, 10, 31),
            'MSFT': datetime(2024, 10, 24),
            'TSLA': datetime(2024, 10, 23),
            # Add more as needed
        }
        
        return earnings_calendar.get(symbol)
    
    def calculate_iv_rank(self, symbol):
        """
        Calculate IV Rank (where current IV stands vs 52-week range)
        Returns: percentage (0-100)
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get historical volatility data
            # This is simplified - in production, use actual IV data
            ticker = self.ib.reqTicker(contract)
            self.ib.sleep(1)
            
            # Placeholder calculation
            # In production, you'd get actual implied volatility from options
            # and compare to 52-week high/low
            
            # For now, return a random-ish number based on recent movement
            # You'll replace this with actual IV calculation
            
            return 75  # Placeholder
            
        except Exception as e:
            logger.error("iv_rank_error", symbol=symbol, error=str(e))
            return None
    
    def check_technical_setup(self, symbol):
        """
        Check if stock has favorable technical setup
        Returns: dict with technical indicators
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get daily bars for technical analysis
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr='60 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < 50:
                return None
            
            # Convert to DataFrame
            df = pd.DataFrame([{
                'date': bar.date,
                'open': bar.open,
                'high': bar.high,
                'low': bar.low,
                'close': bar.close,
                'volume': bar.volume
            } for bar in bars])
            
            # Calculate indicators
            current_price = df.iloc[-1]['close']
            
            # Moving averages
            df['ma20'] = df['close'].rolling(20).mean()
            df['ma50'] = df['close'].rolling(50).mean()
            
            ma20 = df.iloc[-1]['ma20']
            ma50 = df.iloc[-1]['ma50']
            
            # Volume analysis
            avg_volume = df['volume'].tail(20).mean()
            current_volume = df.iloc[-1]['volume']
            volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1
            
            # Trend determination
            above_ma20 = current_price > ma20
            above_ma50 = current_price > ma50
            trending_up = ma20 > ma50
            
            # RSI (simplified)
            delta = df['close'].diff()
            gain = (delta.where(delta > 0, 0)).rolling(14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
            rs = gain / loss
            rsi = 100 - (100 / (1 + rs))
            current_rsi = rsi.iloc[-1]
            
            return {
                'current_price': current_price,
                'ma20': ma20,
                'ma50': ma50,
                'above_ma20': above_ma20,
                'above_ma50': above_ma50,
                'trending_up': trending_up,
                'volume_ratio': volume_ratio,
                'rsi': current_rsi,
                'technical_score': self._calculate_technical_score(
                    above_ma20, above_ma50, trending_up, volume_ratio, current_rsi
                )
            }
            
        except Exception as e:
            logger.error("technical_check_error", symbol=symbol, error=str(e))
            return None
    
    def _calculate_technical_score(self, above_ma20, above_ma50, trending_up, volume_ratio, rsi):
        """Calculate technical score 0-100"""
        score = 0
        
        if above_ma20:
            score += 25
        if above_ma50:
            score += 25
        if trending_up:
            score += 20
        if volume_ratio > 1.2:
            score += 15
        if 40 < rsi < 70:  # Not overbought/oversold
            score += 15
        
        return score
    
    def scan_for_opportunities(self, watchlist):
        """
        Scan watchlist for pre-earnings opportunities
        
        Args:
            watchlist: List of ticker symbols
            
        Returns:
            List of opportunities with scores
        """
        opportunities = []
        
        for symbol in watchlist:
            try:
                logger.info("scanning_symbol", symbol=symbol)
                
                # Check earnings date
                earnings_date = self.get_earnings_date(symbol)
                
                if not earnings_date:
                    continue
                
                days_to_earnings = (earnings_date - datetime.now()).days
                
                # Must be in the sweet spot
                if not (self.min_days_to_earnings <= days_to_earnings <= self.max_days_to_earnings):
                    continue
                
                # Check IV rank
                iv_rank = self.calculate_iv_rank(symbol)
                
                if not iv_rank or iv_rank < self.min_iv_rank:
                    continue
                
                # Check technicals
                technicals = self.check_technical_setup(symbol)
                
                if not technicals:
                    continue
                
                # Calculate overall opportunity score
                opportunity = {
                    'symbol': symbol,
                    'strategy': self.name,
                    'earnings_date': earnings_date,
                    'days_to_earnings': days_to_earnings,
                    'iv_rank': iv_rank,
                    'current_price': technicals['current_price'],
                    'technical_score': technicals['technical_score'],
                    'above_ma20': technicals['above_ma20'],
                    'above_ma50': technicals['above_ma50'],
                    'trending_up': technicals['trending_up'],
                    'volume_ratio': technicals['volume_ratio'],
                    'rsi': technicals['rsi'],
                    'overall_score': self._calculate_overall_score(
                        days_to_earnings, iv_rank, technicals['technical_score']
                    ),
                    'recommended_action': 'BUY_CALL',
                    'exit_date': earnings_date - timedelta(days=1)
                }
                
                opportunities.append(opportunity)
                
                logger.info("opportunity_found", opportunity=opportunity)
                
            except Exception as e:
                logger.error("scan_error", symbol=symbol, error=str(e))
        
        # Sort by overall score
        opportunities.sort(key=lambda x: x['overall_score'], reverse=True)
        
        return opportunities
    
    def _calculate_overall_score(self, days_to_earnings, iv_rank, technical_score):
        """
        Calculate overall opportunity score (0-100)
        
        Weighting:
        - Timing (days to earnings): 30%
        - IV Rank: 40%
        - Technical Setup: 30%
        """
        # Timing score (optimal is 10 days out)
        timing_score = 100 - abs(10 - days_to_earnings) * 10
        timing_score = max(0, min(100, timing_score))
        
        # IV score
        iv_score = min(100, (iv_rank - 50) * 2)  # Scale from 50-100
        
        # Weighted average
        overall = (timing_score * 0.3) + (iv_score * 0.4) + (technical_score * 0.3)
        
        return round(overall, 1)
    
    def get_recommended_options(self, symbol, current_price):
        """
        Get recommended option strikes for the play
        
        Returns: dict with call recommendations
        """
        # Typically want slightly OTM or ATM
        # Round to nearest $5 strike
        atm_strike = round(current_price / 5) * 5
        
        return {
            'symbol': symbol,
            'recommended_strike': atm_strike,
            'alternative_strike': atm_strike + 5,  # One strike OTM
            'contract_type': 'CALL',
            'target_delta': 0.50  # ATM delta
        }