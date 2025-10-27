from ib_insync import *
import pandas as pd
from datetime import datetime, timedelta
import structlog

logger = structlog.get_logger()

class OptionsFlow:
    """
    Strategy: Unusual Options Activity Scanner
    
    Detects:
    1. Unusual Volume (5x+ average)
    2. Large Block Orders (institutional activity)
    3. Put/Call Ratio Extremes
    4. Smart Money Flow (premiums paid, not sold)
    
    Entry Criteria:
    - Unusual call or put volume detected
    - Premium is being BOUGHT (not sold)
    - Aligned with technical setup
    - Liquidity is good
    
    Exit:
    - 50% profit target
    - 50% stop loss
    - Or when flow reverses
    """
    
    def __init__(self, ib):
        self.ib = ib
        self.name = "Options Flow"
        self.min_volume_multiplier = 5  # 5x average
        self.min_premium = 100000  # $100k minimum premium
        
    def get_option_chains(self, symbol):
        """
        Get option chains for a symbol
        Returns available strikes and expirations
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get option chains
            chains = self.ib.reqSecDefOptParams(
                contract.symbol,
                '',
                contract.secType,
                contract.conId
            )
            
            self.ib.sleep(1)
            
            if not chains:
                return None
            
            # Get first chain (usually the most liquid exchange)
            chain = chains[0]
            
            return {
                'exchange': chain.exchange,
                'expirations': sorted(chain.expirations),
                'strikes': sorted(chain.strikes)
            }
            
        except Exception as e:
            logger.error("option_chain_error", symbol=symbol, error=str(e))
            return None
    
    def analyze_option_volume(self, symbol, option_type='CALL'):
        """
        Analyze option volume for unusual activity
        
        Args:
            symbol: Stock ticker
            option_type: 'CALL' or 'PUT'
            
        Returns: dict with volume analysis or None
        """
        try:
            # Get chains
            chains = self.get_option_chains(symbol)
            
            if not chains:
                return None
            
            # Focus on near-term expirations (next 2 months)
            today = datetime.now()
            near_expirations = []
            
            for exp_str in chains['expirations']:
                exp_date = datetime.strptime(exp_str, '%Y%m%d')
                days_to_exp = (exp_date - today).days
                
                if 7 <= days_to_exp <= 60:  # 1 week to 2 months
                    near_expirations.append(exp_str)
            
            if not near_expirations:
                return None
            
            # Get current stock price for strike selection
            stock_contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(stock_contract)
            ticker = self.ib.reqTicker(stock_contract)
            self.ib.sleep(1)
            
            if not ticker.last:
                return None
            
            current_price = ticker.last
            
            # Find strikes near the money (within 10%)
            atm_strikes = [s for s in chains['strikes'] 
                          if 0.9 * current_price <= s <= 1.1 * current_price]
            
            if not atm_strikes:
                return None
            
            unusual_activity = []
            
            # Sample a few key strikes and expirations
            for expiration in near_expirations[:3]:  # Check first 3 expirations
                for strike in atm_strikes[:5]:  # Check 5 strikes around ATM
                    
                    # Create option contract
                    option = Option(
                        symbol=symbol,
                        lastTradeDateOrContractMonth=expiration,
                        strike=strike,
                        right=option_type[0],  # 'C' or 'P'
                        exchange='SMART'
                    )
                    
                    # Qualify and get data
                    self.ib.qualifyContracts(option)
                    self.ib.reqMktData(option, '', False, False)
                    self.ib.sleep(0.5)
                    
                    opt_ticker = self.ib.ticker(option)
                    
                    if not opt_ticker or not opt_ticker.volume:
                        continue
                    
                    current_volume = opt_ticker.volume if opt_ticker.volume else 0
                    
                    # Get average volume (simplified - in production, get historical avg)
                    # For now, use open interest as proxy for normal activity
                    avg_volume = opt_ticker.openInterest * 0.1 if opt_ticker.openInterest else 100
                    
                    if avg_volume == 0:
                        continue
                    
                    volume_ratio = current_volume / avg_volume
                    
                    # Unusual volume detected
                    if volume_ratio >= self.min_volume_multiplier:
                        
                        # Calculate premium
                        premium = 0
                        if opt_ticker.last:
                            premium = opt_ticker.last * current_volume * 100
                        elif opt_ticker.bid and opt_ticker.ask:
                            mid_price = (opt_ticker.bid + opt_ticker.ask) / 2
                            premium = mid_price * current_volume * 100
                        
                        # Must meet minimum premium threshold
                        if premium >= self.min_premium:
                            
                            # Determine if buying or selling (simplified)
                            # In production, use trade flow data
                            bid_size = opt_ticker.bidSize if opt_ticker.bidSize else 0
                            ask_size = opt_ticker.askSize if opt_ticker.askSize else 0
                            
                            # If more volume at ask = buying, at bid = selling
                            flow_direction = 'BUYING' if ask_size > bid_size else 'SELLING'
                            
                            unusual_activity.append({
                                'strike': strike,
                                'expiration': expiration,
                                'option_type': option_type,
                                'current_volume': current_volume,
                                'avg_volume': avg_volume,
                                'volume_ratio': volume_ratio,
                                'premium': premium,
                                'price': opt_ticker.last or ((opt_ticker.bid + opt_ticker.ask) / 2),
                                'open_interest': opt_ticker.openInterest,
                                'flow_direction': flow_direction
                            })
            
            if unusual_activity:
                return {
                    'symbol': symbol,
                    'current_stock_price': current_price,
                    'unusual_options': unusual_activity,
                    'total_premium': sum(opt['premium'] for opt in unusual_activity),
                    'dominant_type': option_type
                }
            
            return None
            
        except Exception as e:
            logger.error("option_volume_error", symbol=symbol, error=str(e))
            return None
    
    def detect_unusual_flow(self, symbol):
        """
        Detect unusual options flow for a symbol
        Checks both calls and puts
        """
        try:
            # Check call flow
            call_flow = self.analyze_option_volume(symbol, 'CALL')
            
            # Check put flow
            put_flow = self.analyze_option_volume(symbol, 'PUT')
            
            # Determine which is more significant
            if call_flow and put_flow:
                if call_flow['total_premium'] > put_flow['total_premium']:
                    dominant_flow = call_flow
                    dominant_flow['sentiment'] = 'BULLISH'
                else:
                    dominant_flow = put_flow
                    dominant_flow['sentiment'] = 'BEARISH'
            elif call_flow:
                dominant_flow = call_flow
                dominant_flow['sentiment'] = 'BULLISH'
            elif put_flow:
                dominant_flow = put_flow
                dominant_flow['sentiment'] = 'BEARISH'
            else:
                return None
            
            return dominant_flow
            
        except Exception as e:
            logger.error("flow_detect_error", symbol=symbol, error=str(e))
            return None
    
    def check_technical_alignment(self, symbol, sentiment):
        """
        Check if unusual flow aligns with technical setup
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)
            
            # Get recent bars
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
                return {'aligned': False, 'score': 0}
            
            df = pd.DataFrame([{
                'close': bar.close,
                'volume': bar.volume
            } for bar in bars])
            
            # Calculate trend
            df['ma10'] = df['close'].rolling(10).mean()
            df['ma20'] = df['close'].rolling(20).mean()
            
            current_price = df.iloc[-1]['close']
            ma10 = df.iloc[-1]['ma10']
            ma20 = df.iloc[-1]['ma20']
            
            # Check alignment
            if sentiment == 'BULLISH':
                aligned = current_price > ma10 and ma10 > ma20
            else:
                aligned = current_price < ma10 and ma10 < ma20
            
            # Score the alignment
            alignment_score = 80 if aligned else 40
            
            return {
                'aligned': aligned,
                'score': alignment_score,
                'trend': 'UP' if ma10 > ma20 else 'DOWN'
            }
            
        except Exception as e:
            logger.error("technical_alignment_error", symbol=symbol, error=str(e))
            return {'aligned': False, 'score': 0}
    
    def scan_for_opportunities(self, watchlist):
        """
        Scan watchlist for unusual options flow
        
        Returns: List of opportunities
        """
        opportunities = []
        
        for symbol in watchlist:
            try:
                logger.info("scanning_symbol", symbol=symbol, strategy=self.name)
                
                # Detect unusual flow
                flow = self.detect_unusual_flow(symbol)
                
                if not flow:
                    continue
                
                # Check technical alignment
                technical = self.check_technical_alignment(symbol, flow['sentiment'])
                
                # Score the opportunity
                flow_score = min(100, (len(flow['unusual_options']) * 15))
                premium_score = min(30, (flow['total_premium'] / 1000000) * 10)
                technical_score = technical['score']
                
                overall_score = (flow_score * 0.4) + (premium_score * 0.3) + (technical_score * 0.3)
                
                opportunity = {
                    'strategy': self.name,
                    'pattern': 'unusual_options_flow',
                    'symbol': symbol,
                    'sentiment': flow['sentiment'],
                    'current_price': flow['current_stock_price'],
                    'total_premium': flow['total_premium'],
                    'num_unusual_contracts': len(flow['unusual_options']),
                    'dominant_type': flow['dominant_type'],
                    'technical_aligned': technical['aligned'],
                    'score': round(overall_score, 1),
                    'recommended_action': f"BUY_{flow['dominant_type']}",
                    'top_flows': flow['unusual_options'][:3]  # Top 3 flows
                }
                
                opportunities.append(opportunity)
                
                logger.info("flow_opportunity_found", opportunity=opportunity)
                
            except Exception as e:
                logger.error("scan_error", symbol=symbol, error=str(e))
        
        # Sort by score
        opportunities.sort(key=lambda x: x['score'], reverse=True)
        
        return opportunities