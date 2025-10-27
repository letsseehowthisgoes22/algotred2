print("🔬 Starting Backtest...")

from ib_insync import *
from config.settings import PAPER_TRADING
from utils.momentum_scanner import FirstHourScanner
import pandas as pd
from datetime import datetime, timedelta
import structlog

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer()
    ]
)

logger = structlog.get_logger()

class ScannerBacktest:
    def __init__(self):
        self.ib = IB()
        self.scanner = None
        self.results = []
        
    def connect(self):
        """Connect to TWS"""
        self.ib.connect(
            host=PAPER_TRADING['host'],
            port=PAPER_TRADING['port'],
            clientId=PAPER_TRADING['client_id']
        )
        print("✅ Connected to TWS\n")
        
    def get_historical_first_hour(self, symbol, date_str):
        """
        Get first hour of trading data for a specific date
        date_str format: '20241001' (YYYYMMDD)
        """
        contract = Stock(symbol, 'SMART', 'USD')
        
        # Get data from 9:30 to 10:30 that day
        end_datetime = f"{date_str} 10:30:00 US/Eastern"
        
        bars = self.ib.reqHistoricalData(
            contract,
            endDateTime=end_datetime,
            durationStr='1 H',
            barSizeSetting='5 mins',
            whatToShow='TRADES',
            useRTH=True,
            formatDate=1
        )
        
        self.ib.sleep(1)
        
        return bars
    
    def analyze_historical_setup(self, bars, symbol, date):
        """Apply scanner logic to historical bars"""
        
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
        
        # Look for the setup at different points in the hour
        setups_found = []
        
        for i in range(3, len(df)):
            window = df.iloc[i-3:i+1]
            
            latest = window.iloc[-1]
            prev = window.iloc[-2]
            
            # Price change
            price_change_pct = ((latest['close'] - prev['close']) / prev['close']) * 100
            
            # Volume
            avg_volume = window['volume'].mean()
            volume_ratio = latest['volume'] / avg_volume if avg_volume > 0 else 1
            
            # Trend
            last_3 = window.tail(3)
            green_bars = sum(last_3['close'] > last_3['open'])
            red_bars = sum(last_3['close'] < last_3['open'])
            
            # Check for bullish setup
            if price_change_pct > 0.3 and green_bars >= 2 and volume_ratio > 1.2:
                score = min(price_change_pct * 10 + (volume_ratio - 1) * 20 + green_bars * 10, 100)
                
                if score >= 70:
                    setups_found.append({
                        'date': date,
                        'symbol': symbol,
                        'time': latest['time'],
                        'direction': 'BULLISH',
                        'entry_price': latest['close'],
                        'price_change': price_change_pct,
                        'volume_ratio': volume_ratio,
                        'score': score
                    })
            
            # Check for bearish setup
            elif price_change_pct < -0.3 and red_bars >= 2 and volume_ratio > 1.2:
                score = min(abs(price_change_pct) * 10 + (volume_ratio - 1) * 20 + red_bars * 10, 100)
                
                if score >= 70:
                    setups_found.append({
                        'date': date,
                        'symbol': symbol,
                        'time': latest['time'],
                        'direction': 'BEARISH',
                        'entry_price': latest['close'],
                        'price_change': price_change_pct,
                        'volume_ratio': volume_ratio,
                        'score': score
                    })
        
        return setups_found
    
    def simulate_trade(self, setup, bars_after_entry):
        """
        Simulate what would have happened if we took this trade
        Assumes: 0DTE options, 50% stop, 50% profit target
        """
        
        if not bars_after_entry or len(bars_after_entry) == 0:
            return None
        
        entry_price = setup['entry_price']
        
        # For simplicity: assume option moves ~3x the underlying % move
        # (This is rough - real backtesting needs actual option data)
        option_multiplier = 3
        
        # Simulate holding for rest of first hour
        max_profit_pct = 0
        max_loss_pct = 0
        
        for bar in bars_after_entry:
            price_change_pct = ((bar.close - entry_price) / entry_price) * 100
            
            if setup['direction'] == 'BULLISH':
                option_pnl_pct = price_change_pct * option_multiplier
            else:
                option_pnl_pct = -price_change_pct * option_multiplier
            
            max_profit_pct = max(max_profit_pct, option_pnl_pct)
            max_loss_pct = min(max_loss_pct, option_pnl_pct)
            
            # Check if hit targets
            if option_pnl_pct >= 50:  # 50% profit target
                return {
                    'outcome': 'WIN',
                    'pnl_pct': 50,
                    'exit_reason': 'profit_target'
                }
            elif option_pnl_pct <= -50:  # 50% stop loss
                return {
                    'outcome': 'LOSS',
                    'pnl_pct': -50,
                    'exit_reason': 'stop_loss'
                }
        
        # End of period - close at market
        final_pnl = max_profit_pct if abs(max_profit_pct) > abs(max_loss_pct) else max_loss_pct
        
        return {
            'outcome': 'WIN' if final_pnl > 0 else 'LOSS',
            'pnl_pct': final_pnl,
            'exit_reason': 'eod_close'
        }
    
    def backtest_date_range(self, symbol, days_back=20):
        """Backtest the strategy over multiple days"""
        
        print(f"📊 Backtesting {symbol} - Last {days_back} trading days\n")
        
        all_trades = []
        
        for i in range(days_back, 0, -1):
            date = datetime.now() - timedelta(days=i)
            date_str = date.strftime('%Y%m%d')
            
            print(f"Testing {date_str}...", end=' ')
            
            # Get historical data
            bars = self.get_historical_first_hour(symbol, date_str)
            
            if not bars or len(bars) < 5:
                print("❌ No data")
                continue
            
            # Find setups
            setups = self.analyze_historical_setup(bars, symbol, date_str)
            
            if not setups:
                print("⚪ No setups")
                continue
            
            # Simulate trades for each setup
            for setup in setups:
                # Get bars after entry for simulation
                entry_time = setup['time']
                bars_after = [b for b in bars if b.date > entry_time]
                
                result = self.simulate_trade(setup, bars_after)
                
                if result:
                    trade = {**setup, **result}
                    all_trades.append(trade)
                    
                    outcome_emoji = "✅" if result['outcome'] == 'WIN' else "❌"
                    print(f"{outcome_emoji} {result['outcome']} ({result['pnl_pct']:.1f}%)")
        
        return all_trades
    
    def print_results(self, trades):
        """Print backtest results"""
        
        if not trades:
            print("\n⚠️  No trades found in backtest period")
            return
        
        df = pd.DataFrame(trades)
        
        wins = df[df['outcome'] == 'WIN']
        losses = df[df['outcome'] == 'LOSS']
        
        print("\n" + "="*60)
        print("📈 BACKTEST RESULTS")
        print("="*60)
        print(f"Total Trades: {len(df)}")
        print(f"Wins: {len(wins)} ({len(wins)/len(df)*100:.1f}%)")
        print(f"Losses: {len(losses)} ({len(losses)/len(df)*100:.1f}%)")
        print(f"\nAverage Win: +{wins['pnl_pct'].mean():.1f}%")
        print(f"Average Loss: {losses['pnl_pct'].mean():.1f}%")
        print(f"\nTotal P&L: {df['pnl_pct'].sum():.1f}%")
        print(f"Average Trade: {df['pnl_pct'].mean():.1f}%")
        
        # Assuming $1500 risk per trade
        risk_per_trade = 1500
        total_pnl_dollars = (df['pnl_pct'].sum() / 100) * risk_per_trade * len(df)
        
        print(f"\nEstimated $ P&L: ${total_pnl_dollars:.2f}")
        print(f"(Based on $1,500 risk per trade)")
        print("="*60)
        
        # Show all trades
        print("\n📋 Trade Details:")
        for i, trade in df.iterrows():
            outcome_emoji = "✅" if trade['outcome'] == 'WIN' else "❌"
            print(f"{outcome_emoji} {trade['date']} {trade['time'].strftime('%H:%M')} "
                  f"{trade['direction'][:4]} {trade['pnl_pct']:+.1f}% ({trade['exit_reason']})")
    
    def run(self, symbol='SPY', days=20):
        """Main backtest runner"""
        try:
            self.connect()
            trades = self.backtest_date_range(symbol, days_back=days)
            self.print_results(trades)
            
        except Exception as e:
            print(f"\n❌ Error: {e}")
            logger.error("backtest_error", error=str(e))
        finally:
            self.ib.disconnect()
            print("\n✅ Backtest complete")

if __name__ == "__main__":
    backtest = ScannerBacktest()
    backtest.run(symbol='SPY', days=20)  # Test last 20 trading days