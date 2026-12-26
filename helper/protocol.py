"""Signed messages between the Mac and Home Assistant.

Both sides hold a key that is only ever copied by hand, inside the pairing code.
Every message is signed with it, so nobody else on the network can change a
command, invent one, or send an old one again, even over plain http.
"""

import base64
import hashlib
import hmac
import json

MAX_SKEW = 120  # seconds the two clocks may differ


def sign(key: str, *parts: str) -> str:
    """Signature over the parts; the lengths keep them apart."""
    text = "".join(f"{len(p)}:{p}" for p in parts)
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def verify(key: str, signature: str, *parts: str) -> bool:
    """Compare without leaking how much of it was right."""
    return hmac.compare_digest(sign(key, *parts).encode(), str(signature).encode())


def pairing_code(url: str, webhook_id: str, key: str) -> str:
    """The text the user copies to the Mac."""
    data = json.dumps({"v": 1, "u": url, "w": webhook_id, "k": key}, separators=(",", ":"))
    return base64.urlsafe_b64encode(data.encode()).decode().rstrip("=")
