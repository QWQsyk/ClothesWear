"""
Brute-force protection for login / registration (sliding window, in memory).

In memory is enough for one server process; with several workers each keeps its own
counters, which still caps guessing at workers × limit.
"""
from __future__ import annotations

import ipaddress
import os
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from fastapi import HTTPException, Request

_lock = threading.Lock()
_hits: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
_SWEEP_EVERY = 1000  # drop expired keys once the table holds this many more than after the last sweep
_next_sweep = _SWEEP_EVERY

# (max events, window seconds)
LIMITS = {
    "login_fail_user": (int(os.getenv("CW_LOGIN_FAIL_PER_USER", "8")), 15 * 60),
    "login_fail_ip": (int(os.getenv("CW_LOGIN_FAIL_PER_IP", "30")), 15 * 60),
    "register_ip": (int(os.getenv("CW_REGISTER_PER_IP", "5")), 60 * 60),
}


def _is_local(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_loopback or a.is_private


def client_ip(request: Request) -> str:
    """
    The caller's address. Behind our own proxies (Next.js, nginx — which connect from a local
    address) the real client is the right-most non-local X-Forwarded-For entry: entries further
    left were written by the client and can be forged.
    """
    peer = request.client.host if request.client else ""
    if not _is_local(peer):
        return peer
    xff = request.headers.get("x-forwarded-for", "")
    for part in reversed([p.strip() for p in xff.split(",") if p.strip()]):
        if not _is_local(part):
            return part
    return peer or "unknown"


def _prune(q: Deque[float], window: int, now: float) -> None:
    while q and q[0] <= now - window:
        q.popleft()


def check(kind: str, key: str) -> None:
    """429 if `key` already used up its `kind` budget."""
    limit, window = LIMITS[kind]
    now = time.monotonic()
    with _lock:
        q = _hits.get((kind, key))  # .get: looking up a key must not create an entry
        if q is None:
            return
        _prune(q, window, now)
        if not q:
            del _hits[(kind, key)]
            return
        if len(q) >= limit:
            wait = int(q[0] + window - now) + 1
            minutes = max(1, (wait + 59) // 60)
            raise HTTPException(status_code=429, detail=f"尝试次数太多，请 {minutes} 分钟后再试",
                                headers={"Retry-After": str(wait)})


def _sweep(now: float) -> None:
    """Forget keys whose events all fell out of their window (otherwise the table only grows)."""
    global _next_sweep
    for k in list(_hits):
        _prune(_hits[k], LIMITS[k[0]][1], now)
        if not _hits[k]:
            del _hits[k]
    _next_sweep = len(_hits) + _SWEEP_EVERY


def hit(kind: str, key: str) -> None:
    with _lock:
        now = time.monotonic()
        _hits[(kind, key)].append(now)
        if len(_hits) >= _next_sweep:
            _sweep(now)


def clear(kind: str, key: str) -> None:
    with _lock:
        _hits.pop((kind, key), None)


def reset_all() -> None:  # tests
    global _next_sweep
    with _lock:
        _hits.clear()
        _next_sweep = _SWEEP_EVERY
