"""Feishu (Lark) message handler.

Handles:
- URL verification (event subscription challenge)
- Message receiving (im.message.receive_v1)
- Message sending (im/v1/messages)
- Access token management
"""
import hashlib
import json
import os
import time
import httpx

FEISHU_BASE = os.environ.get("FEISHU_BASE_URL", "https://open.feishu.cn")
APP_ID = os.environ.get("FEISHU_APP_ID", "")
APP_SECRET = os.environ.get("FEISHU_APP_SECRET", "")
VERIFICATION_TOKEN = os.environ.get("FEISHU_VERIFICATION_TOKEN", "")

_token_cache = {"token": "", "expires_at": 0}


def _get_tenant_access_token() -> str:
    """Get or refresh tenant access token."""
    now = time.time()
    if _token_cache["token"] and now < _token_cache["expires_at"] - 60:
        return _token_cache["token"]

    resp = httpx.post(
        f"{FEISHU_BASE}/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": APP_ID, "app_secret": APP_SECRET},
        timeout=10,
    )
    data = resp.json()
    if data.get("code") != 0:
        raise Exception(f"Failed to get token: {data}")

    _token_cache["token"] = data["tenant_access_token"]
    _token_cache["expires_at"] = now + data.get("expire", 7200)
    return _token_cache["token"]


def verify_signature(timestamp: str, nonce: str, body: str, signature: str) -> bool:
    """Verify Feishu event signature."""
    if not VERIFICATION_TOKEN:
        return True  # Skip verification if not configured
    raw = f"{timestamp}{nonce}{VERIFICATION_TOKEN}{body}"
    expected = hashlib.sha256(raw.encode()).hexdigest()
    return signature == expected


def handle_event(event: dict) -> dict | None:
    """Process a single Feishu event. Returns a reply dict or None.

    Reply dict format: {open_id, msg_type, content}
    """
    event_type = event.get("type", "")
    if event_type == "url_verification":
        return {"challenge": event.get("challenge", "")}

    if event_type == "im.message.receive_v1":
        return _handle_message(event)

    # Ignore other event types
    return None


def _handle_message(event: dict) -> dict | None:
    """Handle an incoming IM message."""
    msg = event.get("message", {})
    msg_type = msg.get("message_type", "")
    content_str = msg.get("content", "{}")

    try:
        content = json.loads(content_str)
    except json.JSONDecodeError:
        content = {}

    text = content.get("text", "").strip()
    if not text:
        return None

    # Get sender info
    sender = event.get("sender", {})
    sender_id = sender.get("sender_id", {})
    open_id = sender_id.get("open_id", "")

    # Get user name (optional, used for greeting)
    user_name = ""
    try:
        user_name = _get_user_name(open_id)
    except Exception:
        pass

    return {
        "open_id": open_id,
        "msg_type": "text",
        "content": text,
        "user_name": user_name,
        "message_id": msg.get("message_id", ""),
    }


def send_text_message(open_id: str, text: str) -> bool:
    """Send a text message to a user via Feishu."""
    token = _get_tenant_access_token()
    body = {
        "receive_id": open_id,
        "msg_type": "text",
        "content": json.dumps({"text": text}),
    }
    resp = httpx.post(
        f"{FEISHU_BASE}/open-apis/im/v1/messages?receive_id_type=open_id",
        headers={"Authorization": f"Bearer {token}"},
        json=body,
        timeout=10,
    )
    data = resp.json()
    return data.get("code") == 0


def _get_user_name(open_id: str) -> str:
    """Get user's name from Feishu."""
    token = _get_tenant_access_token()
    resp = httpx.get(
        f"{FEISHU_BASE}/open-apis/contact/v3/users/{open_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=5,
    )
    data = resp.json()
    if data.get("code") == 0:
        user = data.get("data", {}).get("user", {})
        return user.get("name", "")
    return ""
