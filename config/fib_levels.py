# Fibonacci support levels for current correction
# Updated: Oct 13, 2024
# Remove/update when market regime changes

FIB_LEVELS = {
    # AI Utility
    'IREN': 42,
    'CIFR': 12,
    'GLXY': 33,
    'WULF': 9,
    'CRVW': 128,
    
    # AI Hardware
    'NVDA': 154,
    'TSM': 241,
    'ASML': 875,
    'ARM': 144,
    'AMD': 178,
    
    # AI Connectivity
    'AVGO': 284,
    'ALAB': 180,
    'CRDO': 120,
    'MRVL': 78,
    'ANET': 122,
    
    # Space Economy
    'RKLB': 46,
    'ASTS': 63,
    'RDW': 7,
    'LUNR': 10,
    'PL': 11,
    
    # Nuclear Energy
    'OKLO': 94,
    'CCJ': 69,
    'BWXT': 156,
    'CEG': 301,
    'VRT': 126,
    
    # AI Infrastructure
    'MSFT': 475,
    'AMZN': 211,
    'GOOGL': 212,
    'DOCN': 34,
    'NBIS': 89,
    
    # Cybersecurity
    'CRWD': 433,
    'PANW': 190,
    'ZS': 260,
    'NET': 175,
    'RBRK': 77,
    
    # AI Applications
    'SNOW': 200,
    'PLTR': 133,
    'MDB': 282,
    'DDOG': 136,
    'NOW': 1000,
    
    # Quantum Computing
    'IONQ': 55,
    'RGTI': 30,
    'QBTS': 25,
    'CCCX': 17,
    'ARQQ': 39,
    
    # Robotics
    'TSLA': 383,
    'ISRG': 425,
    'SYM': 50,
    'PRCT': 33,
    'RR': 5,
}

# Your current holdings to monitor closely
PRIORITY_TICKERS = ['CRVW', 'SNOW', 'NVDA', 'COIN', 'APLD']

# Alert when within this % of Fib level
ALERT_THRESHOLD = 0.03  # 3%