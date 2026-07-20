import os
import sys

from dotenv import load_dotenv

load_dotenv()

# Cashback is now set per-shop (Shop.cashback_rate) since each shop is an independent
# business. This is only the default a new shop starts with when the admin doesn't
# specify one.
DEFAULT_CASHBACK_RATE = 0.01

# How long a generated QR (earn or redeem) stays claimable. Keeps a photo of a
# cashier's screen from being claimable indefinitely.
QR_EXPIRY_MINUTES = 30

# Origin(s) allowed to call this API with credentials (cookies). Comma-separated
# for multiple — stripped so "a, b" and "a,b" both work; CORS matching is exact,
# so an unstripped leading space (e.g. " https://example.com") silently never
# matches the browser's real Origin header and just looks like CORS is broken.
FRONTEND_ORIGINS = [
    origin.strip() for origin in os.environ.get("FRONTEND_ORIGINS", "http://localhost:5173").split(",") if origin.strip()
]


def _bool_env(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes")


# Set DEBUG=false for anything beyond a local demo. This gates the fallback
# session secret and the cookie's Secure flag below, so a misconfigured
# deploy fails loudly at startup instead of silently running insecurely.
DEBUG = _bool_env("DEBUG", True)

_DEMO_SESSION_SECRET = "storepass-demo-secret-key-change-me"
SESSION_SECRET = os.environ.get("SESSION_SECRET")
if not SESSION_SECRET:
    if not DEBUG:
        sys.exit(
            "SESSION_SECRET environment variable is required when DEBUG is not enabled — "
            "refusing to start with no session secret outside of local debug mode."
        )
    SESSION_SECRET = _DEMO_SESSION_SECRET

# Cookies only sent over HTTPS. Defaults to the opposite of DEBUG (off for local
# http://localhost dev, on once DEBUG=false) — override explicitly if needed.
SECURE_COOKIES = _bool_env("SECURE_COOKIES", not DEBUG)

# Firebase project used for "Sign in with Google" — ID tokens issued by this
# project are the only ones accepted by google_auth.verify_google_id_token.
FIREBASE_PROJECT_ID = os.environ.get("FIREBASE_PROJECT_ID", "storepass-e4a43")
