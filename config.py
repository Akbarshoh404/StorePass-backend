import os

# Cashback is now set per-shop (Shop.cashback_rate) since each shop is an independent
# business. This is only the default a new shop starts with when the admin doesn't
# specify one.
DEFAULT_CASHBACK_RATE = 0.01

# Origin(s) allowed to call this API with credentials (cookies). Comma-separated for multiple.
FRONTEND_ORIGINS = os.environ.get("FRONTEND_ORIGINS", "http://localhost:5173").split(",")

SESSION_SECRET = os.environ.get("SESSION_SECRET", "storepass-demo-secret-key-change-me")
