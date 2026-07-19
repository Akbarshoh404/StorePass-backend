"""Vercel entrypoint — Vercel's Python runtime builds each file under api/ as
a serverless function and looks for an ASGI/WSGI `app` in it. The real
FastAPI app lives in main.py at the project root; this just re-exports it,
adding the project root to sys.path first since Vercel doesn't do that for
sibling directories automatically.
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import app  # noqa: E402
