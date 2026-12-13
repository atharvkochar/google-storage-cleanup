"""Shared helpers: OAuth sign-in, account check, size formatting."""
import os
import sys

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT_FILE = os.path.join(HERE, "credentials.json")
TOKEN_DIR = os.path.join(HERE, ".tokens")
OUTPUT_DIR = os.path.join(HERE, "output")


def human(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:,.1f} {unit}"
        n /= 1024


def output_path(name):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    return os.path.join(OUTPUT_DIR, name)


def get_service(api, version, scopes, token_name):
    """Sign in (browser opens on first use) and return an API client.

    Each permission level gets its own token file in .tokens/, so a read-only
    report never reuses a token that can delete things.
    """
    if not os.path.exists(CLIENT_FILE):
        sys.exit(f"Missing {CLIENT_FILE}. See README.md, 'Setup'.")
    os.makedirs(TOKEN_DIR, exist_ok=True)
    token_file = os.path.join(TOKEN_DIR, token_name)
    creds = None
    if os.path.exists(token_file):
        creds = Credentials.from_authorized_user_file(token_file, scopes)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CLIENT_FILE, scopes)
            creds = flow.run_local_server(port=0, prompt="select_account")
        with open(token_file, "w") as f:
            f.write(creds.to_json())
    return build(api, version, credentials=creds, cache_discovery=False)


def require_account(actual, expected):
    """Refuse to change anything unless the signed-in account is the one named."""
    if not expected:
        sys.exit("Pass --account you@example.com: changes are only made to the account you name.")
    if actual.lower() != expected.lower():
        sys.exit(f"Refusing: signed in as {actual}, but --account is {expected}. "
                 f"Delete the matching file in .tokens/ and sign in with the right account.")
