from ib_insync import *
import pandas as pd
from datetime import datetime, time
import asyncio
import structlog

logger = structlog.get_logger()

class FirstHourScanner:
    """
    Scans for strong momentum trends in the first hour of trading.
    Focuses on SPY/SPX for liquid, fast-moving scalp opportunities.
    """
    
    def __init__(self, ib):
        self.ib = ib
        self.market_open = time(9, 30)
        self.scan_end = time(10, 30)
        self.watchlist = ['SPY', 'QQQ']  # Start with SPY and QQQ
        self.momentum_threshold = 0.3  # 0.3% move in 5-min bar
        
    def is_trading_hours(self):
        """Check if we're in the first hour of trading"""
        now = datetime.now().time()
        return self.market_open <= now <= self.scan_end
    
    async def analyze_momentum(self, symbol):
        """
        Analyze if the stock has strong momentum worth trading.
        Returns setup dict if conditions met, None otherwise.
        """
        
        # Create contract
        contract = Stock(symbol, 'SMART', 'USD')
        
        # Get last hour of 5-min bars
        bars = self.ib.reqHistoricalData(
            contract,
            endDateTime='',
            durationStr='1 H',
            barSizeSetting='5 mins',
            whatToShow='TRADES',
            useRTH=True
        )
        
        if not bars or len(bars) < 3:
            return None
        
        # Convert to DataFrame
        df = pd.DataFrame([{
            'time': bar.date,
            'open': bar.open,
            'high': bar.high,
            'low': bar.low,
            'close': bar.close,
            'volume': bar.volume
        } for bar in bars])
        
        # Calculate metrics
        latest = df.iloc[-1]
        prev = df.iloc[-2]
        
        # Price change
        price_change_pct = ((latest['close'] - prev['close']) / prev['close']) * 100
        
        # Volume surge
        avg_volume = df['volume'].mean()
        volume_ratio = latest['volume'] / avg_volume if avg_volume > 0 else 1
        
        # Trend consistency (how many of last 3 bars are green/red)
        last_3_bars = df.tail(3)
        green_bars = sum(last_3_bars['close'] > last_3_bars['open'])
        red_bars = sum(last_3_bars['close'] < last_3_bars['open'])
        
        # Determine setup
        setup = None
        
        # BULLISH MOMENTUM
        if price_change_pct > self.momentum_threshold and green_bars >= 2:
            if volume_ratio > 1.2:  # Volume confirming
                setup = {
                    'symbol': symbol,
                    'direction': 'BULLISH',
                    'pattern': 'first_hour_momentum_bull',
                    'price': latest['close'],
                    'price_change': price_change_pct,
                    'volume_ratio': volume_ratio,
                    'consecutive_bars': green_bars,
                    'score': self._calculate_score(price_change_pct, volume_ratio, green_bars),
                    'timestamp': datetime.now(),
                    'reason': f"{symbol} showing strong upward momentum with volume"
                }
        
        # BEARISH MOMENTUM (for puts)
        elif price_change_pct < -self.momentum_threshold and red_bars >= 2:
            if volume_ratio > 1.2:
                setup = {
                    'symbol': symbol,
                    'direction': 'BEARISH',
                    'pattern': 'first_hour_momentum_bear',
                    'price': latest['close'],
                    'price_change': price_change_pct,
                    'volume_ratio': volume_ratio,
                    'consecutive_bars': red_bars,
                    'score': self._calculate_score(abs(price_change_pct), volume_ratio, red_bars),
                    'timestamp': datetime.now(),
                    'reason': f"{symbol} showing strong downward momentum with volume"
                }
        
        return setup
    
    def _calculate_score(self, price_change, volume_ratio, consecutive_bars):
        """Calculate setup quality score (0-100)"""
        score = 0
        score += min(price_change * 10, 40)  # Price momentum
        score += min((volume_ratio - 1) * 20, 30)  # Volume
        score += consecutive_bars * 10  # Consistency
        return min(score, 100)
    
    async def scan_watchlist(self):
        """Scan all tickers for setups"""
        
        if not self.is_trading_hours():
            logger.info("outside_trading_hours", current_time=datetime.now().time())
            return []
        
        setups = []
        
        for symbol in self.watchlist:
            try:
                setup = await self.analyze_momentum(symbol)
                if setup and setup['score'] >= 70:  # High-quality only
                    setups.append(setup)
                    logger.info("setup_detected", setup=setup)
            except Exception as e:
                logger.error("scan_error", symbol=symbol, error=str(e))
        
        return setups