# Paper Trading Configuration
PAPER_TRADING = {
    'host': '127.0.0.1',
    'port': 7497,  # TWS Paper trading port (will be overridden to 4002 if using Gateway)
    'client_id': 1,
    'account': 'DUM422077'
}

# Live Account (READ-ONLY for historical data backtesting)
LIVE_ACCOUNT = {
    'host': '127.0.0.1',
    'port': 7496,  # TWS Live port (will be overridden to 4001 if using Gateway)
    'client_id': 10,  # Different client ID
    'account': 'U21640448'
}

# Risk Parameters
RISK_PARAMS = {
    'max_position_size': 0.02,  # 2% per position
    'max_portfolio_heat': 0.10,  # 10% total risk
    'stop_loss_pct': 0.50,       # 50% of premium
    'profit_target_pct': 0.50    # 50% profit target
}

# Strategy Parameters
STRATEGY_PARAMS = {
    'min_iv_percentile': 70,     # Only trade when IV > 70th percentile
    'min_days_to_earnings': 7,   # At least 7 days before earnings
    'max_days_to_earnings': 45,  # Not more than 45 days out
    'target_delta': 0.30,        # Target 30 delta options
}