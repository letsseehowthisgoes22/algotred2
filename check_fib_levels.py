print("🎯 Checking Fibonacci Support Levels...\n")

from ib_insync import *
from config.settings import PAPER_TRADING
from utils.fib_monitor import FibLevelMonitor

class FibLevelChecker:
    def __init__(self):
        self.ib = IB()
        
    def connect(self):
        self.ib.connect(
            host=PAPER_TRADING['host'],
            port=PAPER_TRADING['port'],
            clientId=PAPER_TRADING['client_id']
        )
        print("✅ Connected to TWS\n")
        
    def run(self, scan_all=False):
        try:
            self.connect()
            monitor = FibLevelMonitor(self.ib)
            
            if scan_all:
                print("📊 Scanning ALL Fibonacci levels (this may take a minute)...\n")
                alerts = monitor.scan_all_levels()
            else:
                print("📊 Scanning YOUR holdings at Fib levels...\n")
                alerts = monitor.scan_priority()
            
            if not alerts:
                print("✅ No stocks near Fib support levels right now\n")
                return
            
            # Sort by priority
            alerts.sort(key=lambda x: (not x['is_priority'], x['distance_pct']))
            
            print("="*60)
            print("🎯 STOCKS NEAR FIBONACCI SUPPORT")
            print("="*60)
            
            for alert in alerts:
                priority_flag = "⭐" if alert['is_priority'] else "  "
                status_emoji = "🟢" if alert['status'] == 'AT_SUPPORT' else "🟡"
                
                print(f"\n{priority_flag} {status_emoji} {alert['symbol']}")
                print(f"   Current: ${alert['current_price']:.2f}")
                print(f"   Fib Level: ${alert['fib_level']:.2f}")
                print(f"   Distance: {alert['distance_pct']:.1f}%")
                print(f"   Status: {alert['status'].replace('_', ' ')}")
                
                if alert['status'] == 'AT_SUPPORT':
                    print(f"   💡 BOUNCE OPPORTUNITY - Watch for reversal")
                else:
                    print(f"   ⚠️  APPROACHING - Watch closely")
            
            print("\n" + "="*60)
            
        finally:
            self.ib.disconnect()
            print("\n✅ Scan complete")

if __name__ == "__main__":
    import sys
    
    # Run with "all" to scan everything, otherwise just your holdings
    scan_all = len(sys.argv) > 1 and sys.argv[1] == 'all'
    
    checker = FibLevelChecker()
    checker.run(scan_all=scan_all)