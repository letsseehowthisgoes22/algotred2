from ib_insync import *
import structlog
from config.fib_levels import FIB_LEVELS, PRIORITY_TICKERS, ALERT_THRESHOLD

logger = structlog.get_logger()

class FibLevelMonitor:
    """
    Monitors stocks approaching Fibonacci support levels.
    Alerts when price gets within 3% of key support.
    """
    
    def __init__(self, ib):
        self.ib = ib
        self.fib_levels = FIB_LEVELS
        self.priority = PRIORITY_TICKERS
        self.alert_threshold = ALERT_THRESHOLD
        
    def check_level(self, symbol, current_price):
        """Check if stock is near its Fib support level"""
        
        if symbol not in self.fib_levels:
            return None
            
        fib_level = self.fib_levels[symbol]
        distance_pct = ((current_price - fib_level) / fib_level)
        
        # Alert if within threshold ABOVE the level (approaching from above)
        if 0 <= distance_pct <= self.alert_threshold:
            return {
                'symbol': symbol,
                'current_price': current_price,
                'fib_level': fib_level,
                'distance_pct': distance_pct * 100,
                'status': 'APPROACHING',
                'is_priority': symbol in self.priority
            }
        
        # Alert if AT or BELOW the level (bounce opportunity)
        elif distance_pct < 0 and abs(distance_pct) <= self.alert_threshold:
            return {
                'symbol': symbol,
                'current_price': current_price,
                'fib_level': fib_level,
                'distance_pct': distance_pct * 100,
                'status': 'AT_SUPPORT',
                'is_priority': symbol in self.priority
            }
        
        return None
    
    def scan_all_levels(self):
        """Scan all Fib levels and return alerts"""
        
        alerts = []
        
        for symbol in self.fib_levels.keys():
            try:
                contract = Stock(symbol, 'SMART', 'USD')
                self.ib.qualifyContracts(contract)
                
                # Get current price (FIXED)
                self.ib.reqMktData(contract)
                self.ib.sleep(1)
                ticker = self.ib.ticker(contract)
                
                if ticker.last and ticker.last > 0:
                    current_price = ticker.last
                elif ticker.bid and ticker.ask:
                    current_price = (ticker.bid + ticker.ask) / 2
                else:
                    continue
                
                alert = self.check_level(symbol, current_price)
                if alert:
                    alerts.append(alert)
                    
            except Exception as e:
                logger.error("fib_scan_error", symbol=symbol, error=str(e))
        
        return alerts
    
    def scan_priority(self):
        """Scan only priority tickers (faster)"""
        
        alerts = []
        
        for symbol in self.priority:
            if symbol not in self.fib_levels:
                continue
                
            try:
                contract = Stock(symbol, 'SMART', 'USD')
                self.ib.qualifyContracts(contract)
                
                # Get current price (FIXED)
                self.ib.reqMktData(contract)
                self.ib.sleep(1)
                ticker = self.ib.ticker(contract)
                
                if ticker.last and ticker.last > 0:
                    current_price = ticker.last
                elif ticker.bid and ticker.ask:
                    current_price = (ticker.bid + ticker.ask) / 2
                else:
                    continue
                
                alert = self.check_level(symbol, current_price)
                if alert:
                    alerts.append(alert)
                    
            except Exception as e:
                logger.error("fib_scan_error", symbol=symbol, error=str(e))
        
        return alerts