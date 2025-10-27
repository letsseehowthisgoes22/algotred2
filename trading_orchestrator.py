"""
TRADING ORCHESTRATOR - Master Controller
Coordinates: Market Intelligence → Strategy Scanner → Risk Manager → Execution
Outputs: Actionable trade thesis with precise parameters
"""

from ib_insync import *
import structlog
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass

# Import master hub
from market_intelligence_master import MasterIntelligenceHub, MarketConditions

# Import scanners
from strategy_scanners.gap_scanner import GapScanner
from strategy_scanners.momentum_scanner import MomentumScanner
from strategy_scanners.mean_reversion_scanner import MeanReversionScanner
from strategy_scanners.breakout_scanner import BreakoutScanner
from strategy_scanners.earnings_scanner import EarningsScanner
from strategy_scanners.options_flow_scanner import OptionsFlowScanner

# Import risk manager
from utils.risk_manager import RiskManager

# Import execution
from utils.trade_executor import TradeExecutor

logger = structlog.get_logger()


@dataclass
class TradingThesis:
    """Complete trading thesis ready for execution"""
    timestamp: datetime

    # Market context
    market_regime: str
    market_opportunity_score: float
    session: str

    # Strategy
    strategy_type: str
    signal: any  # The actual signal object

    # Trade parameters (from signal + risk manager)
    symbol: str
    direction: str
    entry_price: float
    stop_loss: float
    profit_target: float
    position_size: int  # Shares or contracts
    risk_amount: float
    risk_reward: float

    # Confidence
    signal_quality: float
    risk_adjusted_score: float  # Signal quality adjusted by risk manager

    # Execution parameters
    urgency: float
    time_window: str

    # Full context
    thesis_description: str
    risks: List[str]
    catalysts: List[str]

    # Trading decision
    recommended_action: str  # "EXECUTE", "WAIT", "SKIP"
    recommendation_reason: str


class TradingOrchestrator:
    """
    Master orchestrator that coordinates the entire trading pipeline
    """

    def __init__(self, account_value: float, use_gateway=False, use_paper=True):
        self.account_value = account_value
        self.use_gateway = use_gateway
        self.use_paper = use_paper

        # Initialize components
        self.intel_hub = MasterIntelligenceHub(use_gateway, use_paper)
        self.risk_manager = RiskManager(account_value)

        # Track state
        self.current_market_conditions: Optional[MarketConditions] = None
        self.active_thesis: Optional[TradingThesis] = None
        self.trade_history: List[TradingThesis] = []

        logger.info("trading_orchestrator_initialized", account_value=account_value)

    def run_full_analysis(self) -> Optional[TradingThesis]:
        """
        Execute full trading pipeline:
        1. Analyze market
        2. Route to appropriate scanner
        3. Get best signal
        4. Validate with risk manager
        5. Generate trading thesis
        """

        print("\n" + "="*80)
        print("🎯 TRADING ORCHESTRATOR - Full Pipeline")
        print("="*80)

        # STEP 1: Market Intelligence
        print("\n[1/5] Running Market Intelligence Analysis...")
        market_conditions = self.intel_hub.analyze()
        self.current_market_conditions = market_conditions

        # Update risk manager with market conditions
        market_data = {
            'spy_price': market_conditions.spy_price,
            'spy_prev_close': market_conditions.spy_price / (1 + market_conditions.spy_change_pct/100),
            'spy_volume': 0,  # Would need actual volume
            'spy_avg_volume': 0,
            'qqq_price': market_conditions.spy_price * (1 + market_conditions.qqq_change_pct/100),
            'qqq_prev_close': market_conditions.spy_price,
            'vix_level': market_conditions.vix_level,
            'vix_prev_close': market_conditions.vix_level / (1 + market_conditions.vix_change_pct/100),
            'advancers': 1500,
            'decliners': 1500,
            'sector_data': {}
        }

        self.risk_manager.assess_market_conditions(market_data)

        # STEP 2: Route to Scanner
        print(f"\n[2/5] Routing to {market_conditions.recommended_scanner}...")

        scanner = self._get_scanner(market_conditions.recommended_scanner, market_conditions)
        if not scanner:
            print("❌ No scanner available")
            return None

        # STEP 3: Execute Scanner
        print(f"\n[3/5] Executing {market_conditions.recommended_scanner}...")
        signals = scanner.scan()

        if not signals:
            print("\n❌ No signals found")
            return None

        best_signal = signals[0]

        # STEP 4: Risk Validation
        print(f"\n[4/5] Validating with Risk Manager...")

        # Build signal dict for risk manager
        signal_dict = self._signal_to_dict(best_signal, market_conditions.recommended_scanner)

        # Validate
        is_valid, rejection_reason = self.risk_manager.validate_trade(signal_dict)

        if not is_valid:
            print(f"\n❌ Trade rejected by risk manager: {rejection_reason}")
            return None

        # Calculate position size
        contracts, risk_details = self.risk_manager.calculate_position_size(
            symbol=signal_dict['symbol'],
            entry_price=signal_dict['entry_price'],
            stop_loss=signal_dict['stop_loss'],
            strategy_type=signal_dict['strategy_type'],
            signal_strength=signal_dict.get('signal_strength', 0.8)
        )

        if contracts == 0:
            print("\n❌ Position size = 0")
            return None

        # STEP 5: Generate Trading Thesis
        print(f"\n[5/5] Generating Trading Thesis...")

        thesis = self._generate_thesis(
            market_conditions, best_signal, signal_dict,
            contracts, risk_details, market_conditions.recommended_scanner
        )

        self.active_thesis = thesis
        self.trade_history.append(thesis)

        # Display thesis
        self._display_thesis(thesis)

        return thesis

    def _get_scanner(self, scanner_name: str, market_conditions: MarketConditions):
        """Get appropriate scanner instance"""

        # Create IB connection for scanner
        ib = IB()

        # Connect
        if self.use_paper:
            from config.settings import PAPER_TRADING
            config = PAPER_TRADING.copy()
        else:
            from config.settings import LIVE_ACCOUNT
            config = LIVE_ACCOUNT.copy()

        if self.use_gateway:
            config['port'] = 4002 if self.use_paper else 4001

        ib.connect(config['host'], config['port'], config['client_id'])

        # Market conditions dict
        conditions_dict = {
            'regime': market_conditions.regime,
            'session': market_conditions.session,
            'opportunity_score': market_conditions.opportunity_score
        }

        # Route to scanner
        if scanner_name == "gap_scanner":
            return GapScanner(ib, conditions_dict)
        elif scanner_name == "momentum_scanner":
            return MomentumScanner(ib, conditions_dict)
        elif scanner_name == "mean_reversion_scanner":
            return MeanReversionScanner(ib, conditions_dict)
        elif scanner_name == "breakout_scanner":
            return BreakoutScanner(ib, conditions_dict)
        elif scanner_name == "earnings_scanner":
            return EarningsScanner(ib, conditions_dict)
        elif scanner_name == "options_flow_scanner":
            return OptionsFlowScanner(ib, conditions_dict)
        else:
            return None

    def _signal_to_dict(self, signal, scanner_type: str) -> Dict:
        """Convert signal object to dict for risk manager"""

        return {
            'symbol': signal.symbol,
            'entry_price': signal.entry_price,
            'stop_loss': signal.stop_loss,
            'profit_target': getattr(signal, 'profit_target', signal.profit_target_1 if hasattr(signal, 'profit_target_1') else 0),
            'strategy_type': 'scalp' if scanner_type == 'momentum_scanner' else 'swing',
            'signal_strength': signal.setup_quality / 100,
            'score': signal.setup_quality
        }

    def _generate_thesis(self, market_conditions: MarketConditions, signal, signal_dict: Dict,
                         contracts: int, risk_details: Dict, strategy: str) -> TradingThesis:
        """Generate complete trading thesis"""

        # Calculate risk-adjusted score
        risk_adjusted = signal.setup_quality * (self.risk_manager.regime_adjustments.risk_multiplier)

        # Determine action
        if risk_adjusted >= 80:
            action = "EXECUTE"
            reason = "High confidence setup with favorable risk/reward"
        elif risk_adjusted >= 65:
            action = "EXECUTE"
            reason = "Good setup - proceed with caution"
        else:
            action = "WAIT"
            reason = "Setup quality below threshold - wait for better opportunity"

        # Build risks list
        risks = []
        if market_conditions.vix_level > 25:
            risks.append("Elevated volatility")
        if self.risk_manager.consecutive_losses > 0:
            risks.append(f"{self.risk_manager.consecutive_losses} recent losses")
        if hasattr(signal, 'warnings'):
            risks.extend(signal.warnings)

        # Build catalysts
        catalysts = []
        if hasattr(signal, 'catalysts'):
            catalysts.extend(signal.catalysts)
        catalysts.append(f"Market regime: {market_conditions.regime.value}")

        # Thesis description
        thesis_desc = f"""
{signal.symbol} {signal.direction} via {strategy}

MARKET CONTEXT:
- Regime: {market_conditions.regime.value} (Opportunity: {market_conditions.opportunity_score:.0f}/100)
- Session: {market_conditions.session.value}
- SPY: {market_conditions.spy_change_pct:+.2f}% | VIX: {market_conditions.vix_level:.1f}

SIGNAL:
- Quality: {signal.setup_quality:.0f}/100
- {signal.reason}

TRADE PARAMETERS:
- Entry: ${signal.entry_price:.2f}
- Stop: ${signal.stop_loss:.2f}
- Target: ${signal_dict['profit_target']:.2f}
- Position: {contracts} contracts
- Risk: ${risk_details['capital_at_risk']:.0f} ({risk_details['risk_pct_account']:.1f}% of account)
- Risk/Reward: {risk_details['capital_at_risk'] / abs(signal_dict['profit_target'] - signal.entry_price):.2f}

RISK MANAGEMENT:
- Regime Multiplier: {self.risk_manager.regime_adjustments.risk_multiplier:.1f}x
- Max Loss: ${risk_details['max_loss']:.0f}
"""

        thesis = TradingThesis(
            timestamp=datetime.now(),

            market_regime=market_conditions.regime.value,
            market_opportunity_score=market_conditions.opportunity_score,
            session=market_conditions.session.value,

            strategy_type=strategy,
            signal=signal,

            symbol=signal.symbol,
            direction=signal.direction,
            entry_price=signal.entry_price,
            stop_loss=signal.stop_loss,
            profit_target=signal_dict['profit_target'],
            position_size=contracts,
            risk_amount=risk_details['capital_at_risk'],
            risk_reward=risk_details.get('risk_reward', 2.0),

            signal_quality=signal.setup_quality,
            risk_adjusted_score=risk_adjusted,

            urgency=0.7,
            time_window="IMMEDIATE",

            thesis_description=thesis_desc,
            risks=risks,
            catalysts=catalysts,

            recommended_action=action,
            recommendation_reason=reason
        )

        return thesis

    def _display_thesis(self, thesis: TradingThesis):
        """Display trading thesis"""

        print("\n" + "="*80)
        print("📋 TRADING THESIS")
        print("="*80)

        print(thesis.thesis_description)

        if thesis.catalysts:
            print("\nCATALYSTS:")
            for cat in thesis.catalysts:
                print(f"  ✓ {cat}")

        if thesis.risks:
            print("\nRISKS:")
            for risk in thesis.risks:
                print(f"  ⚠️  {risk}")

        print("\n" + "="*80)
        print(f"🎯 RECOMMENDATION: {thesis.recommended_action}")
        print(f"   {thesis.recommendation_reason}")
        print("="*80)

        if thesis.recommended_action == "EXECUTE":
            print("\n✅ Ready for execution")
            print(f"   Use: orchestrator.execute_thesis(thesis)")
        else:
            print("\n⏳ Waiting for better setup")

    def execute_thesis(self, thesis: TradingThesis) -> bool:
        """
        Execute the trading thesis
        Interfaces with TradeExecutor
        """

        if thesis.recommended_action != "EXECUTE":
            print(f"❌ Cannot execute - recommendation is: {thesis.recommended_action}")
            return False

        print(f"\n🚀 Executing thesis for {thesis.symbol}...")

        # Would integrate with TradeExecutor here
        # executor = TradeExecutor(ib, self.account_value)
        # result = executor.place_options_order(signal_dict)

        print("✅ Execution initiated (placeholder)")
        return True

    def get_portfolio_status(self) -> Dict:
        """Get current portfolio and risk status"""

        risk_summary = self.risk_manager.get_risk_summary()
        portfolio_metrics = self.risk_manager.get_portfolio_metrics()

        return {
            'risk_summary': risk_summary,
            'portfolio_metrics': portfolio_metrics,
            'market_conditions': self.current_market_conditions,
            'active_thesis': self.active_thesis
        }


if __name__ == "__main__":
    # Example usage
    orchestrator = TradingOrchestrator(
        account_value=40000,
        use_gateway=False,
        use_paper=True
    )

    # Run full analysis
    thesis = orchestrator.run_full_analysis()

    if thesis and thesis.recommended_action == "EXECUTE":
        # Ready to trade
        print("\n" + "="*80)
        print("Would you like to execute this trade? (y/n)")
        # response = input()
        # if response.lower() == 'y':
        #     orchestrator.execute_thesis(thesis)