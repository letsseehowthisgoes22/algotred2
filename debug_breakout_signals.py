"""
Debug script to see why no breakout signals are triggering
Shows near-misses and helps tune entry criteria
"""

from ib_insync import *
import pandas as pd

def analyze_breakout_opportunities(symbol: str, ib: IB):
    """Check what's preventing breakout signals"""
    print(f"\n{'='*70}")
    print(f"ANALYZING {symbol}")
    print('='*70)
    
    # Fetch data
    contract = Stock(symbol, 'SMART', 'USD')
    ib.qualifyContracts(contract)
    
    bars = ib.reqHistoricalData(
        contract,
        endDateTime='',
        durationStr='365 D',
        barSizeSetting='1 day',
        whatToShow='TRADES',
        useRTH=True,
        formatDate=1
    )
    
    df = util.df(bars)
    df['date'] = pd.to_datetime(df['date'])
    df = df.set_index('date')
    
    # Calculate metrics
    df['52w_high'] = df['high'].rolling(window=252, min_periods=50).max()
    df['avg_volume_20d'] = df['volume'].rolling(window=20, min_periods=10).mean()
    df['volume_ratio'] = df['volume'] / df['avg_volume_20d']
    df['is_at_52w_high'] = df['close'] >= df['52w_high']
    
    print(f"\n📊 DATA SUMMARY")
    print(f"Total days: {len(df)}")
    print(f"Date range: {df.index[0].strftime('%Y-%m-%d')} to {df.index[-1].strftime('%Y-%m-%d')}")
    print(f"Current price: ${df['close'].iloc[-1]:.2f}")
    print(f"52-week high: ${df['52w_high'].iloc[-1]:.2f}")
    
    # Days at 52w high
    days_at_high = df['is_at_52w_high'].sum()
    print(f"\n🎯 BREAKOUT ANALYSIS")
    print(f"Days at/above 52w high: {days_at_high}")
    
    if days_at_high > 0:
        high_days = df[df['is_at_52w_high']]
        print(f"\nRecent 52w highs:")
        for idx, row in high_days.tail(5).iterrows():
            vol_status = "✓" if row['volume_ratio'] >= 1.5 else "✗"
            print(f"  {idx.strftime('%Y-%m-%d')}: ${row['close']:.2f} | "
                  f"Volume: {row['volume_ratio']:.2f}x {vol_status}")
    
    # Near-misses (close to 52w high)
    df['pct_from_high'] = ((df['close'] - df['52w_high']) / df['52w_high']) * 100
    near_highs = df[df['pct_from_high'] > -5]  # Within 5% of high
    
    print(f"\n📈 NEAR-MISSES (within 5% of 52w high)")
    print(f"Total days within 5%: {len(near_highs)}")
    
    if len(near_highs) > 0:
        print(f"\nRecent near-highs:")
        for idx, row in near_highs.tail(5).iterrows():
            vol_status = "✓" if row['volume_ratio'] >= 1.5 else "✗"
            print(f"  {idx.strftime('%Y-%m-%d')}: ${row['close']:.2f} "
                  f"({row['pct_from_high']:.1f}% from high) | "
                  f"Volume: {row['volume_ratio']:.2f}x {vol_status}")
    
    # Volume analysis
    high_vol_days = df[df['volume_ratio'] >= 1.5]
    print(f"\n📊 VOLUME ANALYSIS")
    print(f"Days with 1.5x+ volume: {len(high_vol_days)}")
    print(f"Average volume ratio: {df['volume_ratio'].mean():.2f}x")
    print(f"Max volume ratio: {df['volume_ratio'].max():.2f}x")
    
    # The magic combo: at high + volume
    perfect_signals = df[df['is_at_52w_high'] & (df['volume_ratio'] >= 1.5)]
    print(f"\n✨ PERFECT SIGNALS (52w high + volume)")
    print(f"Total qualifying days: {len(perfect_signals)}")
    
    if len(perfect_signals) > 0:
        print(f"\nShould have triggered trades on:")
        for idx, row in perfect_signals.iterrows():
            print(f"  {idx.strftime('%Y-%m-%d')}: ${row['close']:.2f} | "
                  f"Volume: {row['volume_ratio']:.2f}x")
    
    # Recommendation
    print(f"\n💡 RECOMMENDATION")
    if len(perfect_signals) > 0:
        print("   ⚠️  Signals exist but may need logic fix in backtest")
    elif days_at_high > 0:
        print("   → Lower volume threshold from 1.5x to 1.2x")
    elif len(near_highs) > 0:
        print("   → Stock trending but not breaking out cleanly")
        print("   → Consider 'near-high' strategy instead (within 2% of 52w high)")
    else:
        print("   → Stock in downtrend, no breakout opportunities")
        print("   → Try different stocks or longer timeframe")

def main():
    print("BREAKOUT SIGNAL DEBUGGER")
    print("Analyzing why no trades triggered\n")
    
    ib = IB()
    try:
        ib.connect('127.0.0.1', 7496, clientId=3)
        print("✅ Connected to IBKR\n")
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        return
    
    symbols = ['SPY', 'QQQ', 'NVDA', 'AMD', 'TSLA']
    
    for symbol in symbols:
        try:
            analyze_breakout_opportunities(symbol, ib)
            import time
            time.sleep(1)
        except Exception as e:
            print(f"❌ Error analyzing {symbol}: {e}")
    
    ib.disconnect()
    print("\n✅ Analysis complete!")

if __name__ == "__main__":
    main()