from ib_insync import *
import asyncio
from datetime import datetime
from config.settings import RISK_PARAMS
import structlog

logger = structlog.get_logger()

class TradeExecutor:
    """
    Disciplined trade execution engine that enforces risk management
    and prevents emotional trading decisions.
    """
    
    def __init__(self, ib, account_value):
        self.ib = ib
        self.account_value = account_value
        self.active_positions = {}
        self.daily_pnl = 0
        self.loss_count = 0
        self.is_circuit_breaker_active = False
        
    def calculate_position_size(self, premium, strategy_type='swing'):
        """
        Calculate exact number of contracts based on account risk.
        
        Args:
            premium: Cost per contract
            strategy_type: 'swing' or 'scalp'
        
        Returns:
            Number of contracts to trade
        """
        # Your actual risk levels with $40k account
        if strategy_type == 'swing':
            max_risk = 2000  # Your avg risk for swings
        elif strategy_type == 'scalp':
            max_risk = 1500  # Scalp risk (SPY/QQQ)
        else:
            max_risk = 1200  # Default
            
        # Calculate contracts (premium is per contract, multiply by 100 for options)
        contracts = int(max_risk / (premium * 100))
        
        # Minimum 1, cap based on strategy
        if strategy_type == 'scalp':
            contracts = max(1, min(contracts, 5))  # Max 5 for scalps
        else:
            contracts = max(1, min(contracts, 8))  # Max 8 for swings
        
        logger.info(
            "position_size_calculated",
            premium=premium,
            max_risk=max_risk,
            contracts=contracts,
            strategy=strategy_type
        )
        
        return contracts
    
    async def place_options_order(self, signal):
        """
        Place an options order with automatic stop-loss and profit target.
        
        Args:
            signal: Dict with trade details
        """
        
        # Circuit breaker check
        if self.is_circuit_breaker_active:
            logger.error("circuit_breaker_active", reason="Trading blocked")
            return None
        
        # Validate signal
        if not self._validate_signal(signal):
            return None
            
        # Calculate position size
        contracts = self.calculate_position_size(
            signal['premium'],
            signal.get('strategy_type', 'swing')
        )
        
        # Create option contract
        option = Option(
            symbol=signal['symbol'],
            lastTradeDateOrContractMonth=signal['expiry'],
            strike=signal['strike'],
            right=signal['right'],
            exchange='SMART'
        )
        
        # Qualify the contract
        await self.ib.qualifyContractsAsync(option)
        
        # Create order
        order = MarketOrder(
            action=signal['action'],
            totalQuantity=contracts
        )
        
        # Place the order
        trade = self.ib.placeOrder(option, order)
        
        # Wait for fill
        await asyncio.sleep(2)
        
        if trade.orderStatus.status == 'Filled':
            fill_price = trade.orderStatus.avgFillPrice
            
            # Calculate stop-loss and profit target
            stop_loss_price = fill_price * 0.5  # 50% loss
            profit_target_price = fill_price * 1.5  # 50% gain
            
            # Store position details
            position_id = f"{signal['symbol']}_{signal['expiry']}_{signal['strike']}{signal['right']}"
            self.active_positions[position_id] = {
                'contract': option,
                'entry_price': fill_price,
                'contracts': contracts,
                'stop_loss': stop_loss_price,
                'profit_target': profit_target_price,
                'entry_time': datetime.now(),
                'strategy': signal.get('strategy_type'),
                'reason': signal.get('reason', 'No reason provided')
            }
            
            logger.info(
                "order_filled",
                symbol=signal['symbol'],
                contracts=contracts,
                fill_price=fill_price,
                stop_loss=stop_loss_price,
                profit_target=profit_target_price,
                position_id=position_id
            )
            
            return {
                'success': True,
                'position_id': position_id,
                'contracts': contracts,
                'fill_price': fill_price,
                'stop_loss': stop_loss_price,
                'profit_target': profit_target_price
            }
        else:
            logger.error(
                "order_failed",
                status=trade.orderStatus.status,
                reason=trade.orderStatus.whyHeld
            )
            return None
    
    def _validate_signal(self, signal):
        """Validate trade signal has all required fields"""
        required_fields = ['symbol', 'action', 'strike', 'expiry', 'right', 'premium']
        
        for field in required_fields:
            if field not in signal:
                logger.error("invalid_signal", missing_field=field)
                return False
        
        if signal['action'] not in ['BUY', 'SELL']:
            logger.error("invalid_action", action=signal['action'])
            return False
            
        if signal['right'] not in ['C', 'P']:
            logger.error("invalid_right", right=signal['right'])
            return False
            
        return True
    
    async def monitor_positions(self):
        """
        Monitor all active positions and auto-exit at stop-loss or profit target.
        """
        while True:
            for position_id, pos_data in list(self.active_positions.items()):
                # Get current price
                ticker = self.ib.reqTicker(pos_data['contract'])
                await asyncio.sleep(1)
                
                if ticker.last:
                    current_price = ticker.last
                    
                    # Check stop-loss
                    if current_price <= pos_data['stop_loss']:
                        logger.warning(
                            "stop_loss_hit",
                            position_id=position_id,
                            entry=pos_data['entry_price'],
                            current=current_price
                        )
                        await self._close_position(position_id, current_price, 'STOP_LOSS')
                        self.loss_count += 1
                        
                    # Check profit target
                    elif current_price >= pos_data['profit_target']:
                        logger.info(
                            "profit_target_hit",
                            position_id=position_id,
                            entry=pos_data['entry_price'],
                            current=current_price
                        )
                        await self._close_position(position_id, current_price, 'PROFIT_TARGET')
                        self.loss_count = 0
                
                # Circuit breaker check
                if self.loss_count >= 2:
                    self.activate_circuit_breaker("2 consecutive losses")
                    
            await asyncio.sleep(5)
    
    async def _close_position(self, position_id, exit_price, reason):
        """Close a position"""
        pos_data = self.active_positions[position_id]
        
        # Create closing order
        order = MarketOrder(
            action='SELL',
            totalQuantity=pos_data['contracts']
        )
        
        trade = self.ib.placeOrder(pos_data['contract'], order)
        await asyncio.sleep(2)
        
        # Calculate P&L
        pnl = (exit_price - pos_data['entry_price']) * pos_data['contracts'] * 100
        self.daily_pnl += pnl
        
        logger.info(
            "position_closed",
            position_id=position_id,
            pnl=pnl,
            reason=reason
        )
        
        # Remove from active positions
        del self.active_positions[position_id]
        
        # Check for big win
        if pnl > 2000:
            self.activate_circuit_breaker(f"Big win: ${pnl:.2f}")
    
    def activate_circuit_breaker(self, reason):
        """Activate circuit breaker to stop trading"""
        self.is_circuit_breaker_active = True
        logger.warning("circuit_breaker_activated", reason=reason)
        print(f"\n🚨 CIRCUIT BREAKER ACTIVATED: {reason}")
        print("Trading is now BLOCKED.\n")
    
    def get_daily_summary(self):
        """Get summary of today's trading"""
        return {
            'daily_pnl': self.daily_pnl,
            'active_positions': len(self.active_positions),
            'loss_count': self.loss_count,
            'circuit_breaker': self.is_circuit_breaker_active
        }