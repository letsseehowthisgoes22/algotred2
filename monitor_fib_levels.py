print("🔄 Starting Continuous Fib Level Monitor...\n")

from ib_insync import *
from config.settings import PAPER_TRADING
from utils.fib_monitor import FibLevelMonitor
from datetime import datetime
import time

class ContinuousFibMonitor:
    def __init__(self):
        self.ib = IB()
        self.monitor = None
        self.is_running = True
        
    def connect(self):
        self.ib.connect(
            host=PAPER_TRADING['host'],
            port=PAPER_TRADING['port'],
            clientId=PAPER_TRADING['client_id']
        )
        print("✅ Connected to TWS")
        self.monitor = FibLevelMonitor(self.ib)
        
    def display_alerts(self, alerts):
        """Display any alerts found"""
        
        if not alerts:
            return
        
        # Clear previous output (optional)
        print("\n" + "="*60)
        print(f"🎯 ALERTS AT {datetime.now().strftime('%H:%M:%S')}")
        print("="*60)
        
        for alert in alerts:
            priority_flag = "⭐" if alert['is_priority'] else "  "
            status_emoji = "🟢" if alert['status'] == 'AT_SUPPORT' else "🟡"
            
            print(f"\n{priority_flag} {status_emoji} {alert['symbol']}")
            print(f"   Current: ${alert['current_price']:.2f}")
            print(f"   Fib Level: ${alert['fib_level']:.2f}")
            print(f"   Distance: {alert['distance_pct']:.1f}%")
            
            if alert['status'] == 'AT_SUPPORT':
                print(f"   💡 AT SUPPORT - BOUNCE OPPORTUNITY!")
            else:
                print(f"   ⚠️  APPROACHING SUPPORT")
        
        print("\n" + "="*60)
    
    def run(self, scan_all=False, interval=30):
        """
        Run continuous monitoring
        
        Args:
            scan_all: If True, scan all 50+ stocks. If False, just your holdings
            interval: Seconds between scans (default 30)
        """
        
        try:
            self.connect()
            
            scan_type = "ALL Fibonacci levels" if scan_all else "YOUR holdings"
            print(f"📊 Monitoring: {scan_type}")
            print(f"⏱️  Scan interval: {interval} seconds")
            print(f"🛑 Press Ctrl+C to stop\n")
            
            scan_count = 0
            
            while self.is_running:
                scan_count += 1
                timestamp = datetime.now().strftime('%H:%M:%S')
                
                # Run the scan
                if scan_all:
                    alerts = self.monitor.scan_all_levels()
                else:
                    alerts = self.monitor.scan_priority()
                
                # Display results
                if alerts:
                    self.display_alerts(alerts)
                else:
                    # Just show we're still running
                    print(f"✅ [{timestamp}] Scan #{scan_count} - No alerts", end='\r')
                
                # Wait for next scan
                self.ib.sleep(interval)
                
        except KeyboardInterrupt:
            print("\n\n⏹️  Monitor stopped by user")
        except Exception as e:
            print(f"\n❌ Error: {e}")
        finally:
            if self.ib.isConnected():
                self.ib.disconnect()
            print("✅ Disconnected from TWS")

if __name__ == "__main__":
    import sys
    
    # Parse arguments
    scan_all = 'all' in sys.argv
    
    # Check for custom interval
    interval = 30  # default
    for arg in sys.argv:
        if arg.startswith('interval='):
            try:
                interval = int(arg.split('=')[1])
            except:
                pass
    
    monitor = ContinuousFibMonitor()
    monitor.run(scan_all=scan_all, interval=interval)