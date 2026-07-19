from slowapi import Limiter
from slowapi.util import get_remote_address

# Shared limiter instance — imported by main.py (to register the error handler
# and middleware) and by any router that needs to throttle a specific route.
limiter = Limiter(key_func=get_remote_address)
