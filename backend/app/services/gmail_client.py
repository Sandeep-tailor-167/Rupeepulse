"""Gmail REST API client (httpx, no google-api-python-client dependency).

All calls require a valid OAuth access token with gmail.readonly scope.
Original message bodies are fetched only for pipeline candidates and are
never persisted.
"""
import base64
import time
from typing import Any, Iterator

import httpx

from app.core.config import get_settings

GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"


class GmailAPIError(Exception):
    def __init__(self, message: str, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


# Token refresh callback — the pipeline injects this so 401 can auto-retry.
_on_token_refresh = None

def set_token_refresh_callback(cb):
    global _on_token_refresh
    _on_token_refresh = cb


def _request(access_token: str, method: str, path: str, **kwargs) -> dict:
    url = f"{GMAIL_API}{path}"
    headers = {"Authorization": f"Bearer {access_token}"}
    for attempt in range(4):
        try:
            resp = httpx.request(method, url, headers=headers, timeout=30, **kwargs)
        except httpx.HTTPError as exc:
            raise GmailAPIError(f"network error: {exc}", retryable=True) from exc
        if resp.status_code == 429 or resp.status_code >= 500:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            raise GmailAPIError(f"gmail api {resp.status_code}", resp.status_code, retryable=True)
        if resp.status_code == 401:
            # Give the pipeline a chance to refresh before failing hard.
            if _on_token_refresh:
                new_token = _on_token_refresh()
                if new_token:
                    access_token = new_token
                    continue
            raise GmailAPIError("token expired or revoked", 401)
        if resp.status_code == 403:
            # quota vs permission — treat as retryable quota for 403 rateLimit
            body = resp.text.lower()
            retryable = "ratelimit" in body or "quota" in body
            raise GmailAPIError(f"gmail api 403: {resp.text[:200]}", 403, retryable=retryable)
        if resp.status_code >= 400:
            raise GmailAPIError(f"gmail api {resp.status_code}: {resp.text[:300]}", resp.status_code)
        return resp.json() if resp.content else {}
    raise GmailAPIError("unreachable")


def exchange_code(code: str, redirect_uri: str, client_id: str, client_secret: str) -> dict:
    """Exchange an authorization code for tokens."""
    resp = httpx.post(OAUTH_TOKEN_URL, data={
        "code": code, "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect_uri, "grant_type": "authorization_code",
    }, timeout=30)
    if resp.status_code != 200:
        raise GmailAPIError(f"token exchange failed: {resp.text[:300]}", resp.status_code)
    return resp.json()


def refresh_access_token(refresh_token: str, client_id: str, client_secret: str) -> dict:
    resp = httpx.post(OAUTH_TOKEN_URL, data={
        "refresh_token": refresh_token, "client_id": client_id,
        "client_secret": client_secret, "grant_type": "refresh_token",
    }, timeout=30)
    if resp.status_code != 200:
        raise GmailAPIError(f"token refresh failed: {resp.text[:300]}", resp.status_code)
    return resp.json()


def revoke_token(token: str) -> None:
    try:
        httpx.post("https://oauth2.googleapis.com/revoke", params={"token": token}, timeout=15)
    except httpx.HTTPError:
        pass  # best-effort revocation


def get_profile(access_token: str) -> dict:
    return _request(access_token, "GET", "/profile")


def list_message_ids(access_token: str, query: str = "", max_results: int = 100,
                     page_token: str | None = None) -> tuple[list[str], str | None]:
    params: dict[str, Any] = {"maxResults": min(max_results, 500)}
    if query:
        params["q"] = query
    if page_token:
        params["pageToken"] = page_token
    data = _request(access_token, "GET", "/messages", params=params)
    ids = [m["id"] for m in data.get("messages", [])]
    return ids, data.get("nextPageToken")


def get_message(access_token: str, message_id: str, format: str = "metadata") -> dict:
    params = {"format": format}
    if format == "metadata":
        params["metadataHeaders"] = ["From", "To", "Subject", "Date"]
    return _request(access_token, "GET", f"/messages/{message_id}", params=params)


def get_body_text(access_token: str, message_id: str) -> str:
    """Fetch and decode the plain-text body of a message. In-memory only —
    callers must not persist the result."""
    msg = _request(access_token, "GET", f"/messages/{message_id}", params={"format": "full"})
    payload = msg.get("payload", {})
    parts = payload.get("parts") or [payload]

    def extract(part: dict) -> str:
        data = part.get("body", {}).get("data")
        if not data:
            return ""
        try:
            return base64.urlsafe_b64decode(data + "===").decode("utf-8", "replace")
        except Exception:
            return ""

    # Prefer text/plain, fall back to text/html stripped crudely.
    plain, html = "", ""
    for part in parts:
        mime = part.get("mimeType", "")
        if mime == "text/plain" and not plain:
            plain = extract(part)
        elif mime == "text/html" and not html:
            html = extract(part)
        for sub in part.get("parts") or []:
            smime = sub.get("mimeType", "")
            if smime == "text/plain" and not plain:
                plain = extract(sub)
            elif smime == "text/html" and not html:
                html = extract(sub)
    if plain:
        return plain
    if html:
        import re
        return re.sub(r"<[^>]+>", " ", html)
    return ""


def list_history(access_token: str, start_history_id: str, max_results: int = 500) -> dict:
    return _request(access_token, "GET", "/history", params={
        "startHistoryId": start_history_id, "maxResults": max_results,
        "historyTypes": "messageAdded",
    })


def get_history_id(access_token: str) -> str:
    return str(get_profile(access_token).get("historyId", ""))


def watch(access_token: str, topic_name: str) -> dict:
    """Register Gmail push notifications to a Pub/Sub topic."""
    return _request(access_token, "POST", "/watch", json={
        "topicName": topic_name,
        "labelIds": ["INBOX"],
        "labelFilterBehavior": "include",
    })


def stop_channel(access_token: str) -> dict:
    return _request(access_token, "POST", "/stop")


def discover_message_ids(access_token: str, queries: list[str],
                         max_total: int, page_size: int = 100) -> Iterator[tuple[str, str]]:
    """Run multiple discovery queries, yielding (message_id, query) pairs.
    Dedupes across queries. Yields lazily so callers can checkpoint."""
    seen: set[str] = set()
    yielded = 0
    for q in queries:
        page_token = None
        while yielded < max_total:
            ids, page_token = list_message_ids(
                access_token, query=q, max_results=min(page_size, max_total - yielded),
                page_token=page_token)
            for mid in ids:
                if mid not in seen:
                    seen.add(mid)
                    yielded += 1
                    yield mid, q
            if not page_token:
                break
        if yielded >= max_total:
            return
