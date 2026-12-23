"""Bounded process-local account abuse controls for the local prototype."""
from collections import deque
from hashlib import sha256
from ipaddress import ip_address
from math import ceil
from threading import Lock
from time import monotonic

from django.utils.crypto import salted_hmac


# (network attempts, identity attempts, window seconds)
LIMITS = {
    "login": (20, 5, 300),
    "register": (10, 3, 300),
    "reset": (10, 3, 900),
    "confirm": (20, 5, 900),
}
MAX_BUCKETS = 4096
_buckets = {}
_lock = Lock()


def reset_limits():
    with _lock:
        _buckets.clear()


def consume(request, operation, identity=""):
    """Return seconds to retry, or zero. Never trust forwarded IP headers."""
    try:
        network = str(ip_address(request.META.get("REMOTE_ADDR", "")))
    except ValueError:
        network = "unknown"
    limit_ip, limit_identity, window = LIMITS[operation]
    key_ip = sha256(network.encode()).hexdigest()
    key_identity = salted_hmac(
        "accounts.rate-limit", identity.strip().casefold(), algorithm="sha256",
    ).hexdigest()
    keys = [(operation, "network", key_ip, limit_ip)]
    if identity:
        keys.append((operation, "identity", key_identity, limit_identity))
    with _lock:
        now = monotonic()
        # Expire idle entries and never evict a live throttle under pressure.
        for key, (expiry, _) in list(_buckets.items()):
            if expiry <= now:
                del _buckets[key]
        retry = 0
        for op, kind, digest, limit in keys:
            key = (op, kind, digest)
            entry = _buckets.get(key)
            if entry:
                _, attempts = entry
                while attempts and attempts[0] <= now - window:
                    attempts.popleft()
                if len(attempts) >= limit:
                    retry = max(retry, ceil(attempts[0] + window - now))
        if retry:
            return max(1, retry)
        new_count = sum((op, kind, identifier) not in _buckets for op, kind, identifier, _ in keys)
        if len(_buckets) + new_count > MAX_BUCKETS:
            return max(1, ceil(min(expiry for expiry, _ in _buckets.values()) - now))
        for op, kind, digest, _ in keys:
            key = (op, kind, digest)
            attempts = _buckets.get(key, (0, deque()))[1]
            attempts.append(now)
            _buckets[key] = (now + window, attempts)
    return 0
