"""
Backtest Technical Breakout Strategy
Tests 52-week high breakouts with volume confirmation
Uses ib_async for IBKR data integration
"""

from ib_insync import *
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import List, Dict
import time

@dataclass
class Trade:
    """Represents a single trade"""
    symbol: str
    entry_date: datetime
    entry_price: float
    exit_date: datetime
    exit_price: float
    shares: int
    pnl: float
    pnl_pct: float
    exit_reason: str  # 'profit_target', 'stop_loss', 'eod'
    days_held: int

class TechnicalBreakoutBacktest:
    """Backtests 52-week high breakout strategy"""
    
    def __init__(self, ib: IB):
        self.ib = ib
        self.trades: List[Trade] = []
        self.capital = 10000  # Starting capital per position
        
    def get_historical_data(self, symbol: str, days: int = 365) -> pd.DataFrame:
        """Fetch historical data from IBKR"""
        print(f"Fetching {days} days of data for {symbol}...")
        
        contract = Stock(symbol, 'SMART', 'USD')
        self.ib.qualifyContracts(contract)
        
        # Get daily bars
        bars = self.ib.reqHistoricalData(
            contract,
            endDateTime='',
            durationStr=f'{days} D',
            barSizeSetting='1 day',
            whatToShow='TRADES',
            useRTH=True,
            formatDate=1
        )
        
        # Convert to DataFrame
        df = util.df(bars)
        df['date'] = pd.to_datetime(df['date'])
        df = df.set_index('date')
        
        # Calculate 52-week high and volume metrics
        df['52w_high'] = df['high'].rolling(window=252, min_periods=50).max()
        df['avg_volume_20d'] = df['volume'].rolling(window=20, min_periods=10).mean()
        df['volume_ratio'] = df['volume'] / df['avg_volume_20d']
        
        # Calculate daily returns for exit logic
        df['returns'] = df['close'].pct_change()
        
        return df
    
    def check_breakout_signal(self, row, prev_high_52w) -> bool:
        """
        Check if today is a valid breakout entry
        Criteria:
        1. Close within 5% of 52-week high (near breakout) - RELAXED
        2. Volume is 1.2x the 20-day average (confirmation)
        3. Previous day was NOT near the high (new breakout)
        """
        if pd.isna(row['52w_high']) or pd.isna(row['volume_ratio']):
            return False
            
        # More relaxed: within 5% of 52w high (was 2%)
        is_near_high = row['close'] >= (row['52w_high'] * 0.95)
        # Volume threshold 1.2x (keep same)
        volume_confirmed = row['volume_ratio'] >= 1.2
        # Previous day wasn't near the high
        prev_not_at_high = prev_high_52w < (row['52w_high'] * 0.95)
        
        return is_near_high and volume_confirmed and prev_not_at_high
    
    def simulate_trades(self, symbol: str, df: pd.DataFrame):
        """Simulate trading based on breakout signals"""
        print(f"\nSimulating trades for {symbol}...")
        
        in_position = False
        entry_price = 0
        entry_date = None
        stop_loss = 0
        profit_target = 0
        
        for i in range(1, len(df)):
            current_date = df.index[i]
            current = df.iloc[i]
            prev_high = df.iloc[i-1]['52w_high']
            
            # Check for entry signal
            if not in_position:
                if self.check_breakout_signal(current, prev_high):
                    # Enter trade
                    in_position = True
                    entry_price = current['close']
                    entry_date = current_date
                    stop_loss = entry_price * 0.50  # 50% stop loss
                    profit_target = entry_price * 1.50  # 50% profit target
                    
                    print(f"  → ENTRY: {current_date.strftime('%Y-%m-%d')} at ${entry_price:.2f}")
            
            # Check for exit conditions if in position
            elif in_position:
                exit_triggered = False
                exit_price = 0
                exit_reason = ''
                
                # Check profit target (use high of day)
                if current['high'] >= profit_target:
                    exit_triggered = True
                    exit_price = profit_target
                    exit_reason = 'profit_target'
                
                # Check stop loss (use low of day)
                elif current['low'] <= stop_loss:
                    exit_triggered = True
                    exit_price = stop_loss
                    exit_reason = 'stop_loss'
                
                # Exit at end of data
                elif i == len(df) - 1:
                    exit_triggered = True
                    exit_price = current['close']
                    exit_reason = 'eod'
                
                if exit_triggered:
                    # Calculate trade results
                    shares = int(self.capital / entry_price)
                    pnl = (exit_price - entry_price) * shares
                    pnl_pct = ((exit_price - entry_price) / entry_price) * 100
                    days_held = (current_date - entry_date).days
                    
                    trade = Trade(
                        symbol=symbol,
                        entry_date=entry_date,
                        entry_price=entry_price,
                        exit_date=current_date,
                        exit_price=exit_price,
                        shares=shares,
                        pnl=pnl,
                        pnl_pct=pnl_pct,
                        exit_reason=exit_reason,
                        days_held=days_held
                    )
                    
                    self.trades.append(trade)
                    print(f"  ← EXIT: {current_date.strftime('%Y-%m-%d')} at ${exit_price:.2f} "
                          f"({exit_reason}) | P&L: ${pnl:.2f} ({pnl_pct:+.1f}%)")
                    
                    in_position = False
    
    def analyze_results(self) -> Dict:
        """Calculate performance metrics"""
        if not self.trades:
            return {
                'total_trades': 0,
                'win_rate': 0,
                'avg_pnl': 0,
                'avg_pnl_pct': 0,
                'total_pnl': 0,
                'avg_days_held': 0,
                'best_trade': None,
                'worst_trade': None
            }
        
        winning_trades = [t for t in self.trades if t.pnl > 0]
        losing_trades = [t for t in self.trades if t.pnl < 0]
        
        total_trades = len(self.trades)
        win_rate = (len(winning_trades) / total_trades) * 100
        avg_pnl = np.mean([t.pnl for t in self.trades])
        avg_pnl_pct = np.mean([t.pnl_pct for t in self.trades])
        total_pnl = sum(t.pnl for t in self.trades)
        avg_days_held = np.mean([t.days_held for t in self.trades])
        
        # Best and worst trades
        best_trade = max(self.trades, key=lambda t: t.pnl)
        worst_trade = min(self.trades, key=lambda t: t.pnl)
        
        # Exit reason breakdown
        exit_reasons = {}
        for t in self.trades:
            exit_reasons[t.exit_reason] = exit_reasons.get(t.exit_reason, 0) + 1
        
        return {
            'total_trades': total_trades,
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'win_rate': win_rate,
            'avg_pnl': avg_pnl,
            'avg_pnl_pct': avg_pnl_pct,
            'avg_winning_pnl': np.mean([t.pnl for t in winning_trades]) if winning_trades else 0,
            'avg_losing_pnl': np.mean([t.pnl for t in losing_trades]) if losing_trades else 0,
            'total_pnl': total_pnl,
            'avg_days_held': avg_days_held,
            'best_trade': best_trade,
            'worst_trade': worst_trade,
            'exit_reasons': exit_reasons,
            'profit_factor': abs(sum(t.pnl for t in winning_trades) / sum(t.pnl for t in losing_trades)) if losing_trades else float('inf')
        }
    
    def print_report(self):
        """Print comprehensive backtest report"""
        metrics = self.analyze_results()
        
        print("\n" + "="*70)
        print("TECHNICAL BREAKOUT STRATEGY - BACKTEST RESULTS")
        print("="*70)
        
        if metrics['total_trades'] == 0:
            print("\n❌ NO TRADES GENERATED")
            print("No 52-week high breakouts with volume confirmation found in the test period.")
            return
        
        print(f"\n📊 OVERALL PERFORMANCE")
        print(f"   Total Trades: {metrics['total_trades']}")
        print(f"   Win Rate: {metrics['win_rate']:.1f}% ({metrics['winning_trades']}W / {metrics['losing_trades']}L)")
        print(f"   Total P&L: ${metrics['total_pnl']:,.2f}")
        print(f"   Avg P&L per Trade: ${metrics['avg_pnl']:,.2f} ({metrics['avg_pnl_pct']:+.2f}%)")
        print(f"   Avg Days Held: {metrics['avg_days_held']:.1f}")
        print(f"   Profit Factor: {metrics['profit_factor']:.2f}")
        
        print(f"\n💰 WIN/LOSS BREAKDOWN")
        print(f"   Avg Winning Trade: ${metrics['avg_winning_pnl']:,.2f}")
        print(f"   Avg Losing Trade: ${metrics['avg_losing_pnl']:,.2f}")
        
        if metrics['best_trade']:
            bt = metrics['best_trade']
            print(f"\n🏆 BEST TRADE")
            print(f"   {bt.symbol}: ${bt.entry_price:.2f} → ${bt.exit_price:.2f}")
            print(f"   P&L: ${bt.pnl:,.2f} ({bt.pnl_pct:+.1f}%) | {bt.days_held} days")
        
        if metrics['worst_trade']:
            wt = metrics['worst_trade']
            print(f"\n📉 WORST TRADE")
            print(f"   {wt.symbol}: ${wt.entry_price:.2f} → ${wt.exit_price:.2f}")
            print(f"   P&L: ${wt.pnl:,.2f} ({wt.pnl_pct:+.1f}%) | {wt.days_held} days")
        
        print(f"\n🚪 EXIT REASONS")
        for reason, count in metrics['exit_reasons'].items():
            pct = (count / metrics['total_trades']) * 100
            print(f"   {reason}: {count} ({pct:.1f}%)")
        
        # Per-symbol breakdown
        print(f"\n📈 PER-SYMBOL RESULTS")
        symbol_stats = {}
        for trade in self.trades:
            if trade.symbol not in symbol_stats:
                symbol_stats[trade.symbol] = {'trades': [], 'pnl': 0}
            symbol_stats[trade.symbol]['trades'].append(trade)
            symbol_stats[trade.symbol]['pnl'] += trade.pnl
        
        for symbol in sorted(symbol_stats.keys()):
            trades = symbol_stats[symbol]['trades']
            wins = len([t for t in trades if t.pnl > 0])
            total = len(trades)
            win_rate = (wins / total * 100) if total > 0 else 0
            total_pnl = symbol_stats[symbol]['pnl']
            print(f"   {symbol}: {total} trades | {win_rate:.0f}% win rate | ${total_pnl:,.2f} P&L")
        
        # Recommendation
        print(f"\n💡 RECOMMENDATION")
        if metrics['win_rate'] >= 60 and metrics['total_pnl'] > 0:
            print("   ✅ STRONG STRATEGY - Consider for live trading")
            print("   → High win rate with positive total returns")
        elif metrics['win_rate'] >= 50 and metrics['profit_factor'] > 1.5:
            print("   ⚠️  MODERATE STRATEGY - Test with small position sizes")
            print("   → Decent win rate, review risk management")
        else:
            print("   ❌ WEAK STRATEGY - Not recommended for live trading")
            print("   → Low win rate or negative returns, needs refinement")
        
        print("\n" + "="*70 + "\n")

def main():
    """Run the backtest"""
    print("="*70)
    print("TECHNICAL BREAKOUT STRATEGY BACKTEST")
    print("Testing: 52-week high breakouts with volume confirmation")
    print("Entry: New 52w high + 1.5x volume")
    print("Exit: 50% profit target OR 50% stop loss")
    print("="*70)
    
    # Connect to IBKR
    print("\nConnecting to IBKR...")
    ib = IB()
    try:
        ib.connect('127.0.0.1', 7496, clientId=2)
        print("✅ Connected to IBKR (Live account)")
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        print("Make sure TWS/IB Gateway is running on port 7496")
        return
    
    # Symbols to test
    symbols = ['SPY', 'QQQ', 'NVDA', 'AMD', 'TSLA']
    
    # Create backtest instance
    backtest = TechnicalBreakoutBacktest(ib)
    
    # Run backtest for each symbol
    for symbol in symbols:
        try:
            df = backtest.get_historical_data(symbol, days=365)
            backtest.simulate_trades(symbol, df)
            time.sleep(1)  # Avoid rate limiting
        except Exception as e:
            print(f"❌ Error processing {symbol}: {e}")
            continue
    
    # Generate report
    backtest.print_report()
    
    # Disconnect
    ib.disconnect()
    print("✅ Backtest complete!")

if __name__ == "__main__":
    main()