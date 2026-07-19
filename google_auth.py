from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from config import FIREBASE_PROJECT_ID

_request = google_requests.Request()


def verify_google_id_token(token: str) -> dict:
    """Verifies a Firebase Authentication ID token's signature, expiry, and
    audience against Google's public certificates — no service-account
    credentials needed, unlike the Firebase Admin SDK. Raises ValueError
    (via the underlying google-auth library) on any invalid/expired/
    wrong-audience token.

    Returns the decoded claims, notably "email" and "name".
    """
    return id_token.verify_firebase_token(token, _request, audience=FIREBASE_PROJECT_ID)
