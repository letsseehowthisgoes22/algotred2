from ib_insync import *
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import structlog

logger = structlog.get_logger()

class StatisticalArbitrage:
    """
    Strategy: Statistical Arbitrage / Mean Reversion
    
    Detects:
    1. Price deviation from moving average (mean reversion)
    2. Sector pairs trading (relative strength)
    3. Oversold/Overbought extremes with reversal signals
    
    Entry Criteria:
    - Price > 2 standard deviations from mean
    - Momentum showing exhaustion
    - Volume confirmation on reversal
    
    Exit:
    - Return to mean (MA)
    - 30% profit target
    - 40% stop loss
    """
    
    def __init__(self, ib):
        self.ib = ib
        self.name = "Statistical Arbitrage"
        self.lookback_period = 20  # 20 days for mean calculation
        self.std_dev_threshold = 2  # 2 standard deviations
        
    def calculate_z_score(self, symbol):
        """
        Calculate Z-score: how many std devs current price is from mean
        
        Returns: dict with z-score analysis
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get historical data
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr='60 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < self.lookback_period + 10:
                return None
            
            df = pd.DataFrame([{
                'date': bar.date,
                'close': bar.close,
                'volume': bar.volume
            } for bar in bars])
            
            # Calculate rolling statistics
            df['ma'] = df['close'].rolling(self.lookback_period).mean()
            df['std'] = df['close'].rolling(self.lookback_period).std()
            
            current_price = df.iloc[-1]['close']
            current_ma = df.iloc[-1]['ma']
            current_std = df.iloc[-1]['std']
            
            if current_std == 0:
                return None
            
            # Calculate Z-score
            z_score = (current_price - current_ma) / current_std
            
            # Calculate RSI for momentum exhaustion
            delta = df['close'].diff()
            gain = (delta.where(delta > 0, 0)).rolling(14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
            rs = gain / loss
            rsi = 100 - (100 / (1 + rs))
            current_rsi = rsi.iloc[-1]
            
            # Determine trade setup
            setup = None
            
            # OVERSOLD - potential long
            if z_score < -self.std_dev_threshold and current_rsi < 30:
                setup = {
                    'direction': 'LONG',
                    'reason': 'Oversold mean reversion',
                    'entry_type': 'BUY_CALL'
                }
            
            # OVERBOUGHT - potential short
            elif z_score > self.std_dev_threshold and current_rsi > 70:
                setup = {
                    'direction': 'SHORT',
                    'reason': 'Overbought mean reversion',
                    'entry_type': 'BUY_PUT'
                }
            
            if setup:
                return {
                    'symbol': symbol,
                    'current_price': current_price,
                    'mean': current_ma,
                    'std_dev': current_std,
                    'z_score': z_score,
                    'rsi': current_rsi,
                    'deviation_pct': ((current_price - current_ma) / current_ma) * 100,
                    'setup': setup
                }
            
            return None
            
        except Exception as e:
            logger.error("z_score_error", symbol=symbol, error=str(e))
            return None
    
    def detect_sector_pairs(self, symbol1, symbol2):
        """
        Detect pairs trading opportunity between two correlated stocks
        
        Example: NVDA vs AMD, or MSFT vs GOOGL
        """
        try:
            # Get data for both symbols
            contract1 = Stock(symbol1, 'SMART', 'USD')
            contract2 = Stock(symbol2, 'SMART', 'USD')
            
            self.ib.qualifyContracts(contract1)
            self.ib.qualifyContracts(contract2)
            
            bars1 = self.ib.reqHistoricalData(
                contract1,
                endDateTime='',
                durationStr='60 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            bars2 = self.ib.reqHistoricalData(
                contract2,
                endDateTime='',
                durationStr='60 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars1 or not bars2:
                return None
            
            # Create DataFrames
            df1 = pd.DataFrame([{'date': bar.date, 'close': bar.close} for bar in bars1])
            df2 = pd.DataFrame([{'date': bar.date, 'close': bar.close} for bar in bars2])
            
            # Merge on date
            df = pd.merge(df1, df2, on='date', suffixes=('_1', '_2'))
            
            if len(df) < 30:
                return None
            
            # Calculate ratio
            df['ratio'] = df['close_1'] / df['close_2']
            df['ratio_ma'] = df['ratio'].rolling(20).mean()
            df['ratio_std'] = df['ratio'].rolling(20).std()
            
            current_ratio = df.iloc[-1]['ratio']
            ratio_ma = df.iloc[-1]['ratio_ma']
            ratio_std = df.iloc[-1]['ratio_std']
            
            if ratio_std == 0:
                return None
            
            # Calculate Z-score of the ratio
            ratio_z_score = (current_ratio - ratio_ma) / ratio_std
            
            # Trading opportunity
            if abs(ratio_z_score) > 1.5:  # 1.5 std devs
                
                if ratio_z_score > 1.5:
                    # Symbol 1 expensive vs Symbol 2
                    action = f"SHORT {symbol1}, LONG {symbol2}"
                    trade_type = "Convergence"
                else:
                    # Symbol 1 cheap vs Symbol 2
                    action = f"LONG {symbol1}, SHORT {symbol2}"
                    trade_type = "Convergence"
                
                return {
                    'pair': f"{symbol1}/{symbol2}",
                    'ratio': current_ratio,
                    'ratio_mean': ratio_ma,
                    'ratio_z_score': ratio_z_score,
                    'action': action,
                    'trade_type': trade_type,
                    'score': min(100, abs(ratio_z_score) * 30)
                }
            
            return None
            
        except Exception as e:
            logger.error("pairs_error", symbol1=symbol1, symbol2=symbol2, error=str(e))
            return None
    
    def detect_mean_reversion(self, symbol):
        """
        Detect mean reversion opportunities with confirmation
        """
        try:
            # Get Z-score analysis
            z_analysis = self.calculate_z_score(symbol)
            
            if not z_analysis or not z_analysis.get('setup'):
                return None
            
            # Get additional confirmation
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get intraday data for recent reversal confirmation
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr='3 D',
                barSizeSetting='1 hour',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < 5:
                return None
            
            # Check for reversal signal in last few hours
            recent_bars = bars[-5:]
            
            if z_analysis['setup']['direction'] == 'LONG':
                # Look for bullish reversal
                reversal_confirmed = any(
                    bar.close > bar.open for bar in recent_bars[-2:]
                )
            else:
                # Look for bearish reversal
                reversal_confirmed = any(
                    bar.close < bar.open for bar in recent_bars[-2:]
                )
            
            if not reversal_confirmed:
                return None
            
            # Score the opportunity
            z_score_abs = abs(z_analysis['z_score'])
            score = min(100, (
                (z_score_abs - self.std_dev_threshold) * 30 +  # Deviation score
                (abs(50 - z_analysis['rsi'])) * 0.8 +  # RSI extreme score
                30  # Base score for confirmed reversal
            ))
            
            return {
                'pattern': 'mean_reversion',
                'symbol': symbol,
                'strategy': self.name,
                'current_price': z_analysis['current_price'],
                'mean_price': z_analysis['mean'],
                'z_score': z_analysis['z_score'],
                'rsi': z_analysis['rsi'],
                'deviation_pct': z_analysis['deviation_pct'],
                'direction': z_analysis['setup']['direction'],
                'recommended_action': z_analysis['setup']['entry_type'],
                'reason': z_analysis['setup']['reason'],
                'target_price': z_analysis['mean'],  # Target is return to mean
                'score': round(score, 1)
            }
            
        except Exception as e:
            logger.error("mean_reversion_error", symbol=symbol, error=str(e))
            return None
    
    def scan_for_opportunities(self, watchlist, sector_pairs=None):
        """
        Scan for statistical arbitrage opportunities
        
        Args:
            watchlist: List of symbols
            sector_pairs: List of tuples for pairs trading, e.g. [('NVDA', 'AMD'), ('MSFT', 'GOOGL')]
        
        Returns: List of opportunities
        """
        opportunities = []
        
        # Scan for mean reversion
        for symbol in watchlist:
            try:
                logger.info("scanning_symbol", symbol=symbol, strategy=self.name)
                
                opportunity = self.detect_mean_reversion(symbol)
                
                if opportunity:
                    opportunities.append(opportunity)
                    logger.info("mean_reversion_found", opportunity=opportunity)
                
            except Exception as e:
                logger.error("scan_error", symbol=symbol, error=str(e))
        
        # Scan for pairs trading
        if sector_pairs:
            for pair in sector_pairs:
                try:
                    symbol1, symbol2 = pair
                    logger.info("scanning_pair", pair=f"{symbol1}/{symbol2}")
                    
                    pair_opp = self.detect_sector_pairs(symbol1, symbol2)
                    
                    if pair_opp:
                        pair_opp['strategy'] = self.name
                        pair_opp['pattern'] = 'pairs_trading'
                        opportunities.append(pair_opp)
                        logger.info("pairs_opportunity_found", opportunity=pair_opp)
                    
                except Exception as e:
                    logger.error("pairs_scan_error", pair=pair, error=str(e))
        
        # Sort by score
        opportunities.sort(key=lambda x: x.get('score', 0), reverse=True)
        
        return opportunities