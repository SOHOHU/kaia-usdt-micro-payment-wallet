from decimal import Decimal

# Rebalancing thresholds
DEVIATION_THRESHOLD = Decimal("0.20")        # ±20% relative deviation triggers rebalance
PRICE_ADVANTAGE_THRESHOLD = Decimal("0.005") # >0.5% price advantage triggers rebalance

# Target weights (must sum to 1)
TARGET_WEIGHTS = {
    "TOKEN_A": Decimal("0.3333"),
    "TOKEN_B": Decimal("0.3333"),
    "TOKEN_C": Decimal("0.3334"),
}

# Oracle prices in USD (external price feed)
ORACLE_PRICES = {
    "TOKEN_A": Decimal("2.00"),   # 1 TOKEN_A = $2.00 USD
    "TOKEN_B": Decimal("1.50"),   # 1 TOKEN_B = $1.50 USD
    "TOKEN_C": Decimal("1.00"),   # 1 TOKEN_C = $1.00 USD
}

# Initial pool balances (intentionally imbalanced to trigger rebalance on first run)
# TOKEN_A: 3000 * $2.00 = $6000 (42.9% weight → +28.6% deviation → BREACH)
# TOKEN_B: 2000 * $1.50 = $3000 (21.4% weight → -35.7% deviation → BREACH)
# TOKEN_C: 5000 * $1.00 = $5000 (35.7% weight →  +7.1% deviation → OK)
INITIAL_POOL = {
    "TOKEN_A": Decimal("3000"),
    "TOKEN_B": Decimal("2000"),
    "TOKEN_C": Decimal("5000"),
}

# Initial Weighted Average Cost per asset (USD)
INITIAL_WAC = {
    "TOKEN_A": Decimal("1.80"),
    "TOKEN_B": Decimal("1.50"),
    "TOKEN_C": Decimal("1.20"),
}

# FIX protocol settings
FIX_SENDER_COMP_ID = "RESERVE_POOL"
FIX_VERSION = "FIX.4.4"
