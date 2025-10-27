from ib_insync import *
import asyncio
from datetime import datetime, timedelta
import structlog

logger = structlog.get_logger()

class OrderStager:
    """
    Prepares orders for manual execution.
    Creates the order, calculates everything, but waits for user approval.
    """
    
    def __init__(self, ib, executor):
        self.ib = ib
        self.executor = executor
        self.staged_orders = {}
    
    def _get_nearest_expiry(self, symbol='SPY'):
        """Get nearest expiration date (0DTE for SPY scalps)"""
        today = datetime.now()
        
        # For SPY, find same-day expiry (0DTE)
        # Format: YYYYMMDD
        return today.strftime('%Y%m%d')
    
    async def stage_options_trade(self, setup, strategy_type='scalp'):
        """
        Stage an options trade based on scanner setup.
        Returns order details for user review.
        """
        
        symbol = setup['symbol']
        direction = setup['direction']
        current_price = setup['price']
        
        # Determine strike (round to nearest $1 for SPY/QQQ)
        strike_increment = 1
        
        if direction == 'BULLISH':
            # ATM or slightly OTM call
            strike = round(current_price / strike_increment) * strike_increment
            right = 'C'
        else:
            # ATM or slightly OTM put
            strike = round(current_price / strike_increment) * strike_increment
            right = 'P'
        
        # Get expiry
        expiry = self._get_nearest_expiry(symbol)
        
        # Create option contract
        option = Option(
            symbol=symbol,
            lastTradeDateOrContractMonth=expiry,
            strike=strike,
            right=right,
            exchange='SMART'
        )
        
        # Qualify contract
        try:
            contracts = await self.ib.qualifyContractsAsync(option)
            if not contracts:
                logger.error("contract_not_found", symbol=symbol, strike=strike)
                return None
            option = contracts[0]
        except Exception as e:
            logger.error("qualify_failed", error=str(e))
            return None
        
        # Get current market price
        self.ib.reqMktData(option)
        await asyncio.sleep(2)  # Wait for data
        ticker = self.ib.ticker(option)
        
        # Determine premium
        if ticker.last and ticker.last > 0:
            premium = ticker.last
        elif ticker.bid and ticker.ask:
            premium = (ticker.ask + ticker.bid) / 2
        else:
            logger.error("no_premium_data", symbol=symbol)
            return None
        
        # Calculate position size
        contracts_qty = self.executor.calculate_position_size(premium, strategy_type)
        
        # Calculate targets
        stop_loss_price = premium * 0.5  # 50% loss
        profit_target_price = premium * 1.5  # 50% gain
        
        # Calculate P&L
        max_loss = (premium - stop_loss_price) * contracts_qty * 100
        max_profit = (profit_target_price - premium) * contracts_qty * 100
        
        # Create order ID
        order_id = f"{symbol}_{strike}{right}_{datetime.now().strftime('%H%M%S')}"
        
        # Stage the order
        staged_order = {
            'order_id': order_id,
            'contract': option,
            'symbol': symbol,
            'strike': strike,
            'expiry': expiry,
            'right': right,
            'premium': premium,
            'contracts': contracts_qty,
            'stop_loss': stop_loss_price,
            'profit_target': profit_target_price,
            'max_loss': max_loss,
            'max_profit': max_profit,
            'risk_reward': max_profit / max_loss if max_loss > 0 else 0,
            'setup': setup,
            'strategy_type': strategy_type,
            'staged_at': datetime.now(),
            'executed': False
        }
        
        self.staged_orders[order_id] = staged_order
        
        logger.info("order_staged", order_id=order_id, details=staged_order)
        
        return staged_order
    
    async def execute_staged_order(self, order_id):
        """
        Execute a previously staged order.
        This is what happens when you click 'Execute'.
        """
        
        if order_id not in self.staged_orders:
            logger.error("order_not_found", order_id=order_id)
            return None
        
        staged = self.staged_orders[order_id]
        
        if staged['executed']:
            logger.warning("order_already_executed", order_id=order_id)
            return None
        
        # Create the market order
        order = MarketOrder(
            action='BUY',
            totalQuantity=staged['contracts']
        )
        
        # Place the order
        trade = self.ib.placeOrder(staged['contract'], order)
        
        # Wait for fill
        await asyncio.sleep(3)
        
        if trade.orderStatus.status == 'Filled':
            fill_price = trade.orderStatus.avgFillPrice
            
            # Mark as executed
            staged['executed'] = True
            staged['fill_price'] = fill_price
            staged['fill_time'] = datetime.now()
            
            # Add to executor's active positions
            position_id = f"{staged['symbol']}_{staged['expiry']}_{staged['strike']}{staged['right']}"
            self.executor.active_positions[position_id] = {
                'contract': staged['contract'],
                'entry_price': fill_price,
                'contracts': staged['contracts'],
                'stop_loss': staged['stop_loss'],
                'profit_target': staged['profit_target'],
                'entry_time': datetime.now(),
                'strategy': staged['strategy_type'],
                'reason': staged['setup']['reason']
            }
            
            logger.info(
                "order_executed",
                order_id=order_id,
                fill_price=fill_price,
                position_id=position_id
            )
            
            return {
                'success': True,
                'order_id': order_id,
                'position_id': position_id,
                'fill_price': fill_price,
                'contracts': staged['contracts']
            }
        else:
            logger.error(
                "order_execution_failed",
                order_id=order_id,
                status=trade.orderStatus.status
            )
            return None
    
    def cancel_staged_order(self, order_id):
        """Cancel a staged order"""
        if order_id in self.staged_orders:
            del self.staged_orders[order_id]
            logger.info("order_cancelled", order_id=order_id)
            return True
        return False
    
    def get_staged_orders(self):
        """Get all currently staged orders"""
        return [order for order in self.staged_orders.values() if not order['executed']]