"""Multi-user session store for Daojia backend.

Maps feishu_user_id -> Daojia session cookies.
Persists to JSON file on Render.com disk.
"""
import json
import os
import time
from pathlib import Path

SESSION_DIR = Path(os.environ.get("SESSION_DIR", "/data/sessions"))
SESSION_DIR.mkdir(parents=True, exist_ok=True)

# In-memory cache: {feishu_user_id: {cookies: {}, email: str, logged_in_at: timestamp, name: str}}
_sessions: dict = {}


def _session_path(user_id: str) -> Path:
    safe = user_id.replace("/", "_").replace("\\", "_")
    return SESSION_DIR / f"{safe}.json"


def load_all_sessions():
    """Load all saved sessions from disk into memory."""
    global _sessions
    for f in SESSION_DIR.glob("*.json"):
        try:
            with open(f) as fp:
                _sessions[f.stem] = json.load(fp)
        except (json.JSONDecodeError, IOError):
            pass


def get_session(user_id: str) -> dict | None:
    """Get session for a feishu user, checking expiry first."""
    sess = _sessions.get(user_id)
    if not sess:
        # Try loading from disk
        path = _session_path(user_id)
        if path.exists():
            try:
                with open(path) as f:
                    sess = json.load(f)
                    _sessions[user_id] = sess
            except (json.JSONDecodeError, IOError):
                return None
        else:
            return None
    return sess


def save_session(user_id: str, cookies: dict, email: str, name: str = ""):
    """Save session cookies for a feishu user."""
    sess = {
        "cookies": cookies,
        "email": email,
        "name": name,
        "logged_in_at": time.time(),
    }
    _sessions[user_id] = sess
    with open(_session_path(user_id), "w") as f:
        json.dump(sess, f, indent=2)


def clear_session(user_id: str):
    """Remove a user's session."""
    _sessions.pop(user_id, None)
    path = _session_path(user_id)
    if path.exists():
        path.unlink()


def is_session_expired(user_id: str, max_age_hours: int = 24) -> bool:
    """Check if a session is older than max_age_hours."""
    sess = get_session(user_id)
    if not sess:
        return True
    age = time.time() - sess.get("logged_in_at", 0)
    return age > max_age_hours * 3600


def get_active_users() -> list[str]:
    """Return list of feishu user IDs with active sessions."""
    return list(_sessions.keys())


# Load all saved sessions on startup
load_all_sessions()
