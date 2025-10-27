print("🚀 Scanner starting...")

from ib_insync import *
from config.settings import PAPER_TRADING
from utils.trade_executor import TradeExecutor
from utils.momentum_scanner import FirstHourScanner
from utils.order_stager import OrderStager
import structlog
from datetime import datetime

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer()
    ]
)

logger = structlog.get_logger()

class TradingInterface:
    def __init__(self):
        self.ib = IB()
        self.executor = None
        self.scanner = None
        self.stager = None
        
    def connect(self):
        """Connect to TWS"""
        self.ib.connect(
            host=PAPER_TRADING['host'],
            port=PAPER_TRADING['port'],
            clientId=PAPER_TRADING['client_id']
        )
        
        print("✅ Connected to TWS (Paper Trading)")
        
        # Get account value
        account_summary = self.ib.accountSummary()
        self.ib.sleep(1)  # Wait for data
        
        net_liquidation = [v for v in account_summary if v.tag == 'NetLiquidation']
        if net_liquidation:
            account_value = float(net_liquidation[0].value)
        else:
            account_value = 40000  # Default to your account size
        
        print(f"💰 Account Value: ${account_value:,.2f}\n")
        
        # Initialize components
        self.executor = TradeExecutor(self.ib, account_value)
        self.scanner = FirstHourScanner(self.ib)
        self.stager = OrderStager(self.ib, self.executor)
        
    def display_setup(self, setup):
        """Display detected setup"""
        print("\n" + "="*60)
        print("🔔 HIGH PROBABILITY SETUP DETECTED")
        print("="*60)
        print(f"Symbol: {setup['symbol']}")
        print(f"Direction: {setup['direction']}")
        print(f"Current Price: ${setup['price']:.2f}")
        print(f"Price Change: {setup['price_change']:.2f}%")
        print(f"Volume Ratio: {setup['volume_ratio']:.2f}x")
        print(f"Quality Score: {setup['score']:.0f}/100")
        print(f"Reason: {setup['reason']}")
        print("="*60 + "\n")
    
    def display_staged_order(self, order):
        """Display staged order"""
        print("\n" + "="*60)
        print("📋 ORDER READY FOR REVIEW")
        print("="*60)
        print(f"Order ID: {order['order_id']}")
        print(f"\nContract: {order['symbol']} {order['strike']}{order['right']}")
        print(f"Premium: ${order['premium']:.2f}")
        print(f"Contracts: {order['contracts']}")
        print(f"Total Cost: ${order['premium'] * order['contracts'] * 100:.2f}")
        print(f"\nMax Loss: ${order['max_loss']:.2f}")
        print(f"Max Profit: ${order['max_profit']:.2f}")
        print(f"Risk/Reward: {order['risk_reward']:.2f}:1")
        print("="*60)
        
    def run_scan(self):
        """Run a single scan"""
        
        print(f"\n🔍 Scanning at {datetime.now().strftime('%H:%M:%S')}...")
        
        if not self.scanner.is_trading_hours():
            print("⏸️  Outside trading hours (9:30-10:30 AM ET)")
            return
        
        # Get setups
        setups = self.ib.run(self.scanner.scan_watchlist())
        
        if not setups:
            print("📊 No high-quality setups detected")
            return
        
        for setup in setups:
            self.display_setup(setup)
            
            # Stage order
            print("⚙️  Preparing order...")
            staged_order = self.ib.run(
                self.stager.stage_options_trade(setup, strategy_type='scalp')
            )
            
            if staged_order:
                self.display_staged_order(staged_order)
                print("\n⏭️  Order staged (manual execution required)")
            else:
                print("❌ Could not stage order\n")
    
    def run(self):
        """Main loop"""
        try:
            self.connect()
            
            print("\n🚀 Starting First Hour Momentum Scanner")
            print(f"📊 Watching: {', '.join(self.scanner.watchlist)}")
            print("⏰ Active: 9:30 AM - 10:30 AM ET")
            print("🎯 Scanning every 30 seconds\n")
            print("Press Ctrl+C to stop\n")
            
            while True:
                self.run_scan()
                print("\n⏳ Next scan in 30 seconds...\n")
                self.ib.sleep(30)
                
        except KeyboardInterrupt:
            print("\n\n⏹️  Scanner stopped by user")
        except Exception as e:
            print(f"\n❌ Error: {e}")
            logger.error("scanner_error", error=str(e))
        finally:
            self.ib.disconnect()
            print("✅ Disconnected from TWS")

if __name__ == "__main__":
    interface = TradingInterface()
    interface.run()