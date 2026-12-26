"""Gmail API service: OAuth flow + message fetching (metadata + body)."""
import base64
import logging
from typing import Any

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

from app.core.config import get_settings

log = logging.getLogger("gmail")

SCOPES = [
    "https://www.googleapis.com/auth/gmail.metadata",
    "https://www.googleapis.com/auth/gmail.readonly",
]


def _client_config() -> dict:
    import json
    from pathlib import Path

    from app.core.config import BASE_DIR

    path = Path(get_settings().google_client_secret_path)
    if not path.is_absolute():
        path = BASE_DIR / path
    data = json.loads(path.read_text())
    # file may be {"web": {...}} or {"installed": {...}}
    cfg = data.get("web") or data.get("installed") or data
    return {"web": cfg} if "web" not in data and "installed" not in data else data


def auth_url(state: str) -> tuple[str, str | None]:
    """Build the consent URL. Returns (url, code_verifier) — the verifier must be
    kept and passed back to exchange_code() or Google rejects the code."""
    flow = Flow.from_client_config(
        _client_config(),
        scopes=SCOPES,
        redirect_uri=get_settings().gmail_redirect_uri,
    )
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        state=state,
    )
    return auth_url, flow.code_verifier


def exchange_code(code: str, code_verifier: str | None = None) -> tuple[Credentials, dict[str, Any]]:
    flow = Flow.from_client_config(
        _client_config(),
        scopes=SCOPES,
        redirect_uri=get_settings().gmail_redirect_uri,
    )
    if code_verifier:
        flow.code_verifier = code_verifier
    flow.fetch_token(code=code)
    creds = flow.credentials
    # fetch the Gmail address
    svc = build("gmail", "v1", credentials=creds, cache_discovery=False)
    profile = svc.users().getProfile(userId="me").execute()
    return creds, {"email": profile.get("emailAddress"), "historyId": profile.get("historyId")}


def credentials_from(refresh_token: str, scopes: str | None) -> Credentials:
    from app.core.encryption import decrypt

    return Credentials(
        token=None,
        refresh_token=decrypt(refresh_token),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=_client_id(),
        client_secret=_client_secret(),
        scopes=(scopes or "").split() or SCOPES,
    )


def _client_id() -> str:
    cfg = _client_config()
    web = cfg.get("web") or cfg.get("installed") or cfg
    return web["client_id"]


def _client_secret() -> str:
    cfg = _client_config()
    web = cfg.get("web") or cfg.get("installed") or cfg
    return web["client_secret"]


def service_for(creds: Credentials):
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def list_message_ids(service, query: str, max_results: int = 500) -> list[str]:
    """Paginate through messages.list for a query; returns all IDs."""
    ids: list[str] = []
    page_token = None
    while True:
        resp = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=min(500, max_results - len(ids)), pageToken=page_token)
            .execute()
        )
        ids.extend(m["id"] for m in resp.get("messages", []))
        page_token = resp.get("nextPageToken")
        if not page_token or len(ids) >= max_results:
            break
    return ids[:max_results]


def get_message(service, msg_id: str, fmt: str = "full") -> dict[str, Any]:
    return service.users().messages().get(userId="me", id=msg_id, format=fmt).execute()


def extract_headers(msg: dict[str, Any]) -> dict[str, str]:
    headers = {}
    for h in msg.get("payload", {}).get("headers", []):
        headers[h["name"].lower()] = h["value"]
    return headers


def start_watch(service, topic_name: str) -> dict[str, Any]:
    """Register a Gmail watch → Pub/Sub topic. Returns {historyId, expiration}."""
    return service.users().watch(
        userId="me", body={"topicName": topic_name, "labelIds": ["INBOX"]}
    ).execute()


def extract_body_text(msg: dict[str, Any]) -> str:
    """Pull readable text from a full Gmail message payload."""
    chunks: list[str] = []

    def walk(part: dict):
        mime = part.get("mimeType", "")
        body = part.get("body", {})
        data = body.get("data")
        if data and ("text/plain" in mime or "text/html" in mime):
            try:
                text = base64.urlsafe_b64decode(data + "===").decode("utf-8", "replace")
                chunks.append(text)
            except Exception:
                pass
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(msg.get("payload", {}))
    if not chunks:
        # fallback: snippet
        return msg.get("snippet", "")
    # prefer plain text: join all, strip html tags roughly
    import re

    out = []
    for c in chunks:
        if "<" in c and ">" in c:
            c = re.sub(r"<[^>]+>", " ", c)
            c = re.sub(r"\s+", " ", c)
        out.append(c)
    return "\n".join(out)[:20000]
