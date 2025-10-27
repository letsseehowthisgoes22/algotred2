from ib_insync import IB, util
import asyncio
from config.settings import PAPER_TRADING

async def test_connection():
    ib = IB()
    
    try:
        print("Attempting to connect to TWS...")
        await ib.connectAsync(
            host=PAPER_TRADING['host'],
            port=PAPER_TRADING['port'],
            clientId=PAPER_TRADING['client_id']
        )
        
        print("✅ Connected successfully!")
        print(f"Account: {ib.wrapper.accounts}")
        
        # Get account summary
        account_values = ib.accountValues()
        for v in account_values[:5]:  # Show first 5 values
            print(f"{v.tag}: {v.value}")
        
        ib.disconnect()
        print("✅ Disconnected successfully!")
        
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        print("\nMake sure:")
        print("1. TWS is running")
        print("2. You're logged into Paper Trading")
        print("3. API settings are enabled (port 7497)")

if __name__ == "__main__":
    asyncio.run(test_connection())
