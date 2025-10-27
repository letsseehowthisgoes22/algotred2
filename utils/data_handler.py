"""
Data Handler - Fetches and processes market data
Integrates with IBKR for real-time and historical data
"""

from ib_insync import *
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)


class DataHandler:
    """
    Handles all data fetching and processing for the trading system
    """

    def __init__(self, ib: IB):
        self.ib = ib
        self.cache = {}  # Simple cache for market data

    def get_current_price(self, symbol: str) -> Optional[float]:
        """Get current price for a symbol"""
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)

            self.ib.reqMktData(contract, '', False, False)
            self.ib.sleep(0.5)

            ticker = self.ib.ticker(contract)

            if ticker.last:
                return float(ticker.last)
            elif ticker.bid and ticker.ask:
                return (float(ticker.bid) + float(ticker.ask)) / 2
            else:
                return None

        except Exception as e:
            logger.error(f"Error getting price for {symbol}: {e}")
            return None

    def get_historical_bars(
        self,
        symbol: str,
        duration: str = '30 D',
        bar_size: str = '1 day',
        what_to_show: str = 'TRADES'
    ) -> pd.DataFrame:
        """
        Get historical data as DataFrame

        Args:
            symbol: Stock symbol
            duration: Duration string (e.g., '30 D', '1 Y')
            bar_size: Bar size (e.g., '1 day', '5 mins', '1 hour')
            what_to_show: What to show ('TRADES', 'MIDPOINT', 'BID', 'ASK')

        Returns:
            DataFrame with OHLCV data
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)

            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr=duration,
                barSizeSetting=bar_size,
                whatToShow=what_to_show,
                useRTH=True,
                formatDate=1
            )

            self.ib.sleep(1)

            if not bars:
                return pd.DataFrame()

            df = util.df(bars)
            df['date'] = pd.to_datetime(df['date'])
            df = df.set_index('date')

            return df

        except Exception as e:
            logger.error(f"Error getting historical data for {symbol}: {e}")
            return pd.DataFrame()

    def get_option_chain(self, symbol: str, expiration: datetime) -> List[Dict]:
        """
        Get option chain for a symbol and expiration

        Args:
            symbol: Underlying symbol
            expiration: Expiration date

        Returns:
            List of option contracts with details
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

            options = []

            for chain in chains:
                if chain.exchange != 'SMART':
                    continue

                # Filter by expiration
                exp_str = expiration.strftime('%Y%m%d')
                if exp_str not in chain.expirations:
                    continue

                # Get strikes
                for strike in chain.strikes:
                    # Call
                    call = Option(
                        symbol, exp_str, strike, 'C', 'SMART'
                    )

                    # Put
                    put = Option(
                        symbol, exp_str, strike, 'P', 'SMART'
                    )

                    options.extend([
                        {'contract': call, 'type': 'call', 'strike': strike},
                        {'contract': put, 'type': 'put', 'strike': strike}
                    ])

            return options

        except Exception as e:
            logger.error(f"Error getting option chain for {symbol}: {e}")
            return []

    def get_market_depth(self, symbol: str, depth: int = 5) -> Dict:
        """
        Get market depth (Level 2 data)

        Args:
            symbol: Stock symbol
            depth: Number of levels (default 5)

        Returns:
            Dict with bids and asks
        """
        try:
            contract = Stock(symbol, 'SMART', 'USD')
            self.ib.qualifyContracts(contract)

            # Request market depth
            self.ib.reqMktDepth(contract, numRows=depth)
            self.ib.sleep(1)

            ticker = self.ib.ticker(contract)

            # Get DOM data
            bids = [(dom.price, dom.size) for dom in ticker.domBids]
            asks = [(dom.price, dom.size) for dom in ticker.domAsks]

            # Cancel market depth
            self.ib.cancelMktDepth(contract)

            return {
                'symbol': symbol,
                'bids': bids,
                'asks': asks,
                'timestamp': datetime.now()
            }

        except Exception as e:
            logger.error(f"Error getting market depth for {symbol}: {e}")
            return {'bids': [], 'asks': []}

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate common technical indicators

        Args:
            df: DataFrame with OHLCV data

        Returns:
            DataFrame with added indicators
        """
        if df.empty:
            return df

        # Moving averages
        df['sma_20'] = df['close'].rolling(window=20).mean()
        df['sma_50'] = df['close'].rolling(window=50).mean()
        df['sma_200'] = df['close'].rolling(window=200).mean()

        # Exponential moving averages
        df['ema_9'] = df['close'].ewm(span=9, adjust=False).mean()
        df['ema_20'] = df['close'].ewm(span=20, adjust=False).mean()
        df['ema_50'] = df['close'].ewm(span=50, adjust=False).mean()

        # RSI (14-period)
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))

        # ATR (14-period)
        high_low = df['high'] - df['low']
        high_close = abs(df['high'] - df['close'].shift())
        low_close = abs(df['low'] - df['close'].shift())
        true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        df['atr'] = true_range.rolling(window=14).mean()

        # Bollinger Bands
        df['bb_middle'] = df['close'].rolling(window=20).mean()
        bb_std = df['close'].rolling(window=20).std()
        df['bb_upper'] = df['bb_middle'] + (bb_std * 2)
        df['bb_lower'] = df['bb_middle'] - (bb_std * 2)

        # Volume indicators
        df['volume_sma'] = df['volume'].rolling(window=20).mean()
        df['volume_ratio'] = df['volume'] / df['volume_sma']

        # MACD
        exp1 = df['close'].ewm(span=12, adjust=False).mean()
        exp2 = df['close'].ewm(span=26, adjust=False).mean()
        df['macd'] = exp1 - exp2
        df['macd_signal'] = df['macd'].ewm(span=9, adjust=False).mean()
        df['macd_hist'] = df['macd'] - df['macd_signal']

        return df

    def get_volatility(self, symbol: str, period: int = 30) -> float:
        """
        Calculate historical volatility

        Args:
            symbol: Stock symbol
            period: Period in days

        Returns:
            Annualized volatility (%)
        """
        try:
            df = self.get_historical_bars(symbol, duration=f'{period*2} D')

            if df.empty:
                return 0

            # Calculate daily returns
            df['returns'] = df['close'].pct_change()

            # Annualized volatility
            volatility = df['returns'].std() * np.sqrt(252) * 100

            return round(volatility, 2)

        except Exception as e:
            logger.error(f"Error calculating volatility for {symbol}: {e}")
            return 0

    def is_market_open(self) -> bool:
        """Check if market is currently open"""
        try:
            now = datetime.now()

            # Market hours: Monday-Friday, 9:30 AM - 4:00 PM ET
            if now.weekday() >= 5:  # Weekend
                return False

            market_open = now.replace(hour=9, minute=30, second=0)
            market_close = now.replace(hour=16, minute=0, second=0)

            return market_open <= now <= market_close

        except Exception as e:
            logger.error(f"Error checking market hours: {e}")
            return False

    def get_account_info(self) -> Dict:
        """Get account information"""
        try:
            account_values = self.ib.accountValues()

            info = {}
            for av in account_values:
                info[av.tag] = av.value

            return {
                'net_liquidation': float(info.get('NetLiquidation', 0)),
                'cash': float(info.get('TotalCashValue', 0)),
                'buying_power': float(info.get('BuyingPower', 0)),
                'maintenance_margin': float(info.get('MaintMarginReq', 0))
            }

        except Exception as e:
            logger.error(f"Error getting account info: {e}")
            return {}

    def get_positions(self) -> List[Dict]:
        """Get current positions"""
        try:
            positions = self.ib.positions()

            position_list = []
            for pos in positions:
                position_list.append({
                    'symbol': pos.contract.symbol,
                    'quantity': pos.position,
                    'avg_cost': pos.avgCost,
                    'market_value': pos.marketValue,
                    'unrealized_pnl': pos.unrealizedPNL
                })

            return position_list

        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []