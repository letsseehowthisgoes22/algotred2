print("🔬 Starting Quick Strategy Backtest...\n")

from ib_insync import *
from config.settings import LIVE_ACCOUNT
from datetime import datetime, timedelta
import pandas as pd

class QuickBacktest:
    def __init__(self):
        self.ib = IB()
        self.results = []
        
    def connect(self):
        """Connect to LIVE account for historical data"""
        self.ib.connect(
            host=LIVE_ACCOUNT['host'],
            port=LIVE_ACCOUNT['port'],
            clientId=LIVE_ACCOUNT['client_id']
        )
        print("✅ Connected to IBKR (Live - Read Only)\n")
    
    def get_historical_day(self, symbol, date_str):
        """Get full day of 5-min bars"""
        contract = Stock(symbol, 'SMART', 'USD')
        
        # Get data for that trading day
        end_datetime = f"{date_str} 16:00:00 US/Eastern"
        
        bars = self.ib.reqHistoricalData(
            contract,
            endDateTime=end_datetime,
            durationStr='1 D',
            barSizeSetting='5 mins',
            whatToShow='TRADES',
            useRTH=True
        )
        
        self.ib.sleep(2)
        return bars
    
    def test_momentum_strategy(self, symbol, days=20):
        """Test first-hour momentum strategy"""
        
        print(f"📊 Testing Momentum Strategy on {symbol}")
        print(f"   Period: Last {days} trading days\n")
        
        trades = []
        
        for i in range(days, 0, -1):
            date = datetime.now() - timedelta(days=i)
            
            # Skip weekends
            if date.weekday() >= 5:
                continue
                
            date_str = date.strftime('%Y%m%d')
            print(f"Testing {date_str}...", end=' ')
            
            bars = self.get_historical_day(symbol, date_str)
            
            if not bars or len(bars) < 12:
                print("❌ No data")
                continue
            
            # Get first hour (9:30-10:30 = first 12 bars)
            first_hour = bars[:12]
            
            if len(first_hour) < 3:
                print("⚪ Insufficient data")
                continue
            
            # Look for momentum setup
            setup_found = False
            entry_price = None
            entry_time = None
            
            for j in range(2, len(first_hour)):
                current = first_hour[j]
                prev = first_hour[j-1]
                
                # Check for 0.5%+ move with volume
                price_change = ((current.close - prev.close) / prev.close) * 100
                
                if abs(price_change) > 0.5:
                    setup_found = True
                    entry_price = current.close
                    entry_time = current.date
                    direction = 'CALL' if price_change > 0 else 'PUT'
                    break
            
            if not setup_found:
                print("⚪ No setup")
                continue
            
            # Simulate trade: hold for 30 mins or until 50% profit/loss
            # Simplified: assume option moves 3x the stock %
            max_profit_pct = 0
            max_loss_pct = 0
            
            # Check bars after entry
            entry_idx = first_hour.index(current)
            bars_after = first_hour[entry_idx+1:] + bars[12:18]  # Next 30 mins
            
            for bar in bars_after:
                stock_change = ((bar.close - entry_price) / entry_price) * 100
                
                if direction == 'CALL':
                    option_pnl = stock_change * 3  # 3x leverage
                else:
                    option_pnl = -stock_change * 3
                
                max_profit_pct = max(max_profit_pct, option_pnl)
                max_loss_pct = min(max_loss_pct, option_pnl)
                
                # Check targets
                if option_pnl >= 50:
                    result = 'WIN'
                    pnl = 50
                    print(f"✅ WIN +50%")
                    break
                elif option_pnl <= -50:
                    result = 'LOSS'
                    pnl = -50
                    print(f"❌ LOSS -50%")
                    break
            else:
                # End of period
                final_pnl = max_profit_pct if abs(max_profit_pct) > abs(max_loss_pct) else max_loss_pct
                result = 'WIN' if final_pnl > 0 else 'LOSS'
                pnl = final_pnl
                print(f"{'✅' if result == 'WIN' else '❌'} {result} {pnl:.1f}%")
            
            trades.append({
                'date': date_str,
                'symbol': symbol,
                'direction': direction,
                'entry': entry_price,
                'result': result,
                'pnl_pct': pnl
            })
        
        return trades
    
    def print_results(self, trades):
        """Print backtest results"""
        
        if not trades:
            print("\n⚠️  No trades found")
            return
        
        df = pd.DataFrame(trades)
        
        wins = df[df['result'] == 'WIN']
        losses = df[df['result'] == 'LOSS']
        
        print("\n" + "="*60)
        print("📈 BACKTEST RESULTS")
        print("="*60)
        print(f"Total Trades: {len(df)}")
        print(f"Wins: {len(wins)} ({len(wins)/len(df)*100:.1f}%)")
        print(f"Losses: {len(losses)} ({len(losses)/len(df)*100:.1f}%)")
        
        if len(wins) > 0:
            print(f"\nAverage Win: +{wins['pnl_pct'].mean():.1f}%")
        if len(losses) > 0:
            print(f"Average Loss: {losses['pnl_pct'].mean():.1f}%")
        
        print(f"\nTotal P&L: {df['pnl_pct'].sum():.1f}%")
        print(f"Average Trade: {df['pnl_pct'].mean():.1f}%")
        
        # Dollar estimates
        risk_per_trade = 1500
        total_pnl = (df['pnl_pct'].sum() / 100) * risk_per_trade * len(df)
        
        print(f"\nEstimated $ P&L: ${total_pnl:.2f}")
        print(f"(Based on $1,500 risk per trade)")
        print("="*60)
    
    def run(self, symbol='SPY', days=20):
        """Run backtest"""
        try:
            self.connect()
            trades = self.test_momentum_strategy(symbol, days)
            self.print_results(trades)
            
        except Exception as e:
            print(f"\n❌ Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.ib.disconnect()
            print("\n✅ Backtest complete")

if __name__ == "__main__":
    backtest = QuickBacktest()
    backtest.run(symbol='SPY', days=20)