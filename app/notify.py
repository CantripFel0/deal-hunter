"""Phone push via ntfy (free). Install the ntfy app, subscribe to your topic name, done."""
import httpx


def send(settings: dict, title: str, message: str, click: str = "", image: str = "") -> tuple[bool, str]:
    topic = (settings.get("ntfy_topic") or "").strip()
    if not topic:
        return False, "No ntfy topic set"
    payload = {"topic": topic, "title": title, "message": message, "tags": ["moneybag"]}
    if click:
        payload["click"] = click
    if image:
        payload["attach"] = image
    try:
        r = httpx.post((settings.get("ntfy_server") or "https://ntfy.sh").rstrip("/"), json=payload, timeout=15)
        r.raise_for_status()
        return True, "Sent"
    except httpx.HTTPError as e:
        return False, f"ntfy failed: {e}"
