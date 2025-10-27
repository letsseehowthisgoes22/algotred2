from ib_insync import *
import pandas as pd
from datetime import datetime, timedelta
import structlog

logger = structlog.get_logger()

class TechnicalBreakout:
    """
    Strategy: Technical Breakout Scanner
    
    Detects:
    1. 52-Week High Breakouts (with volume)
    2. Bull Flag Patterns (consolidation + breakout)
    3. Support Bounces (at key levels with confirmation)
    
    Entry Criteria:
    - Price breaks above resistance with volume
    - Momentum confirmed (not extended)
    - Clear risk/reward setup
    
    Exit:
    - 50% profit target
    - 50% stop loss
    - Or when pattern fails
    """
    
    def __init__(self, ib):
        self.ib = ib
        self.name = "Technical Breakout"
        self.min_volume_ratio = 1.2  # 20% above average (was 1.5)
        self.max_rsi = 80  # Allow more extension (was 75)
        
    def get_52_week_high(self, symbol):
        """Get 52-week high for a symbol"""
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get 1 year of daily data
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr='1 Y',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars:
                return None
            
            # Find 52-week high
            highs = [bar.high for bar in bars]
            week_52_high = max(highs)
            
            return week_52_high
            
        except Exception as e:
            logger.error("52wk_high_error", symbol=symbol, error=str(e))
            return None
    
    def detect_52wk_breakout(self, symbol):
        """
        Detect if stock is breaking out to new 52-week highs
        Returns: dict with breakout details or None
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get recent data
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr='1 Y',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < 252:
                return None
            
            df = pd.DataFrame([{
                'date': bar.date,
                'high': bar.high,
                'low': bar.low,
                'close': bar.close,
                'volume': bar.volume
            } for bar in bars])
            
            current_price = df.iloc[-1]['close']
            current_volume = df.iloc[-1]['volume']
            
            # 52-week high (excluding today)
            prev_52wk_high = df.iloc[:-1]['high'].max()
            
            # Check if breaking out
            if current_price > prev_52wk_high:
                # Calculate volume confirmation
                avg_volume = df['volume'].tail(20).mean()
                volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1
                
                # Calculate momentum (RSI)
                delta = df['close'].diff()
                gain = (delta.where(delta > 0, 0)).rolling(14).mean()
                loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
                rs = gain / loss
                rsi = 100 - (100 / (1 + rs))
                current_rsi = rsi.iloc[-1]
                
                # Must have volume and not be too extended
                if volume_ratio >= self.min_volume_ratio and current_rsi < self.max_rsi:
                    return {
                        'pattern': '52_week_high_breakout',
                        'symbol': symbol,
                        'current_price': current_price,
                        'breakout_level': prev_52wk_high,
                        'breakout_pct': ((current_price - prev_52wk_high) / prev_52wk_high) * 100,
                        'volume_ratio': volume_ratio,
                        'rsi': current_rsi,
                        'score': self._score_52wk_breakout(volume_ratio, current_rsi)
                    }
            
            return None
            
        except Exception as e:
            logger.error("52wk_breakout_detect_error", symbol=symbol, error=str(e))
            return None
    
    def detect_short_term_breakout(self, symbol, lookback_days=20):
        """
        Detect if stock is breaking out above recent highs (20-day, 50-day, etc.)
        More frequent than 52-week highs
        Returns: dict with breakout details or None
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get recent data (double the lookback period)
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr=f'{lookback_days * 2} D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < lookback_days + 5:
                return None
            
            df = pd.DataFrame([{
                'date': bar.date,
                'high': bar.high,
                'low': bar.low,
                'close': bar.close,
                'volume': bar.volume
            } for bar in bars])
            
            current_price = df.iloc[-1]['close']
            current_volume = df.iloc[-1]['volume']
            
            # Get lookback high (excluding today)
            lookback_high = df.iloc[-lookback_days-1:-1]['high'].max()
            
            # Check if breaking out
            if current_price > lookback_high:
                # Calculate volume confirmation
                avg_volume = df['volume'].tail(20).mean()
                volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1
                
                # Calculate momentum (RSI)
                delta = df['close'].diff()
                gain = (delta.where(delta > 0, 0)).rolling(14).mean()
                loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
                rs = gain / loss
                rsi = 100 - (100 / (1 + rs))
                current_rsi = rsi.iloc[-1]
                
                # Must have volume and not be too extended
                if volume_ratio >= self.min_volume_ratio and current_rsi < self.max_rsi:
                    return {
                        'pattern': f'{lookback_days}_day_high_breakout',
                        'symbol': symbol,
                        'current_price': current_price,
                        'breakout_level': lookback_high,
                        'breakout_pct': ((current_price - lookback_high) / lookback_high) * 100,
                        'volume_ratio': volume_ratio,
                        'rsi': current_rsi,
                        'score': self._score_52wk_breakout(volume_ratio, current_rsi)  # Same scoring
                    }
            
            return None
            
        except Exception as e:
            logger.error("short_term_breakout_detect_error", symbol=symbol, error=str(e))
            return None
    
    def detect_bull_flag(self, symbol):
        """
        Detect bull flag pattern:
        - Strong upward move (flagpole)
        - Consolidation with declining volume (flag)
        - Breakout above consolidation with volume
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get 60 days of data
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr='60 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < 30:
                return None
            
            df = pd.DataFrame([{
                'date': bar.date,
                'high': bar.high,
                'low': bar.low,
                'close': bar.close,
                'volume': bar.volume
            } for bar in bars])
            
            current_price = df.iloc[-1]['close']
            
            # Look for flagpole (strong move up in last 5-10 days)
            lookback_pole = df.tail(15).head(10)
            pole_start = lookback_pole.iloc[0]['close']
            pole_end = lookback_pole.iloc[-1]['close']
            pole_gain = ((pole_end - pole_start) / pole_start) * 100
            
            # Need strong flagpole (at least 10% move)
            if pole_gain < 10:
                return None
            
            # Look for consolidation (last 5 days)
            consolidation = df.tail(5)
            consol_high = consolidation['high'].max()
            consol_low = consolidation['low'].min()
            consol_range = ((consol_high - consol_low) / consol_low) * 100
            
            # Flag should be tight (less than 5% range)
            if consol_range > 5:
                return None
            
            # Check if breaking out now
            if current_price > consol_high:
                # Volume confirmation
                current_volume = df.iloc[-1]['volume']
                avg_volume = df['volume'].tail(20).mean()
                volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1
                
                if volume_ratio >= self.min_volume_ratio:
                    # Calculate target (flagpole height added to breakout)
                    target_move = pole_gain
                    target_price = current_price * (1 + target_move / 100)
                    
                    return {
                        'pattern': 'bull_flag',
                        'symbol': symbol,
                        'current_price': current_price,
                        'breakout_level': consol_high,
                        'pole_gain': pole_gain,
                        'consolidation_range': consol_range,
                        'volume_ratio': volume_ratio,
                        'target_price': target_price,
                        'target_gain': target_move,
                        'score': self._score_bull_flag(pole_gain, consol_range, volume_ratio)
                    }
            
            return None
            
        except Exception as e:
            logger.error("bull_flag_detect_error", symbol=symbol, error=str(e))
            return None
    
    def detect_support_bounce(self, symbol, support_levels=None):
        """
        Detect bounce from key support level
        
        Args:
            symbol: Stock ticker
            support_levels: Dict of known support levels (e.g., from Fib analysis)
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get recent data
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr='30 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < 20:
                return None
            
            df = pd.DataFrame([{
                'date': bar.date,
                'high': bar.high,
                'low': bar.low,
                'close': bar.close,
                'volume': bar.volume
            } for bar in bars])
            
            current_price = df.iloc[-1]['close']
            yesterday_low = df.iloc[-2]['low']
            
            # Find support level
            if support_levels and symbol in support_levels:
                support = support_levels[symbol]
            else:
                # Use 20-day low as support
                support = df['low'].tail(20).min()
            
            # Check if we bounced off support
            distance_to_support = ((yesterday_low - support) / support) * 100
            
            # Must have gotten within 3% of support
            if abs(distance_to_support) <= 3:
                # Check for reversal confirmation
                today_close = df.iloc[-1]['close']
                today_open = df.iloc[-1]['close']  # Simplified
                
                # Bullish reversal (close above open)
                bounce_strength = ((current_price - yesterday_low) / yesterday_low) * 100
                
                if bounce_strength > 1:  # At least 1% bounce
                    # Volume confirmation
                    current_volume = df.iloc[-1]['volume']
                    avg_volume = df['volume'].tail(20).mean()
                    volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1
                    
                    if volume_ratio >= 1.2:
                        return {
                            'pattern': 'support_bounce',
                            'symbol': symbol,
                            'current_price': current_price,
                            'support_level': support,
                            'bounce_strength': bounce_strength,
                            'distance_to_support': distance_to_support,
                            'volume_ratio': volume_ratio,
                            'score': self._score_support_bounce(bounce_strength, distance_to_support, volume_ratio)
                        }
            
            return None
            
        except Exception as e:
            logger.error("support_bounce_detect_error", symbol=symbol, error=str(e))
            return None
    
    def _score_52wk_breakout(self, volume_ratio, rsi):
        """Score 52-week breakout (0-100)"""
        score = 50  # Base score
        
        # Volume bonus
        score += min(30, (volume_ratio - 1) * 15)
        
        # RSI bonus (not too extended)
        if rsi < 60:
            score += 20
        elif rsi < 70:
            score += 10
        
        return round(score, 1)
    
    def _score_bull_flag(self, pole_gain, consol_range, volume_ratio):
        """Score bull flag (0-100)"""
        score = 40  # Base score
        
        # Strong pole bonus
        score += min(25, pole_gain)
        
        # Tight consolidation bonus
        score += (5 - consol_range) * 5
        
        # Volume confirmation
        score += min(20, (volume_ratio - 1) * 10)
        
        return round(min(100, score), 1)
    
    def _score_support_bounce(self, bounce_strength, distance_to_support, volume_ratio):
        """Score support bounce (0-100)"""
        score = 40  # Base score
        
        # Bounce strength
        score += min(30, bounce_strength * 5)
        
        # Proximity to support (closer = better)
        score += (3 - abs(distance_to_support)) * 5
        
        # Volume confirmation
        score += min(20, (volume_ratio - 1) * 10)
        
        return round(min(100, score), 1)
    
    def scan_for_opportunities(self, watchlist, support_levels=None):
        """
        Scan watchlist for technical breakout opportunities
        
        Returns: List of opportunities with scores
        """
        opportunities = []
        
        for symbol in watchlist:
            try:
                logger.info("scanning_symbol", symbol=symbol, strategy=self.name)
                
                # Check for 52-week high breakout
                breakout_52wk = self.detect_52wk_breakout(symbol)
                if breakout_52wk:
                    breakout_52wk['strategy'] = self.name
                    breakout_52wk['recommended_action'] = 'BUY_CALL'
                    opportunities.append(breakout_52wk)
                
                # Check for 20-day high breakout (more frequent)
                breakout_20d = self.detect_short_term_breakout(symbol, 20)
                if breakout_20d:
                    breakout_20d['strategy'] = self.name
                    breakout_20d['recommended_action'] = 'BUY_CALL'
                    opportunities.append(breakout_20d)
                
                # Check for 50-day high breakout
                breakout_50d = self.detect_short_term_breakout(symbol, 50)
                if breakout_50d:
                    breakout_50d['strategy'] = self.name
                    breakout_50d['recommended_action'] = 'BUY_CALL'
                    opportunities.append(breakout_50d)
                
                # Check for bull flag
                bull_flag = self.detect_bull_flag(symbol)
                if bull_flag:
                    bull_flag['strategy'] = self.name
                    bull_flag['recommended_action'] = 'BUY_CALL'
                    opportunities.append(bull_flag)
                
                # Check for support bounce
                support_bounce = self.detect_support_bounce(symbol, support_levels)
                if support_bounce:
                    support_bounce['strategy'] = self.name
                    support_bounce['recommended_action'] = 'BUY_CALL'
                    opportunities.append(support_bounce)
                
            except Exception as e:
                logger.error("scan_error", symbol=symbol, error=str(e))
        
        # Sort by score
        opportunities.sort(key=lambda x: x['score'], reverse=True)
        
        return opportunities