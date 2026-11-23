"""Shared match storage for Vercel, with an in-memory local development mode."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from typing import AsyncIterator

from server.session import MatchSession

ROOM_TTL_SECONDS = 6 * 60 * 60
LOCK_TTL_MS = 30_000
LOCK_WAIT_SECONDS = 10
_LOCK_RELEASE_SCRIPT = (
    "if redis.call('GET', KEYS[1]) == ARGV[1] then "
    "return redis.call('DEL', KEYS[1]) else return 0 end"
)

_local_rooms: dict[str, str] = {}
_local_versions: dict[str, int] = {}
_local_locks: dict[str, asyncio.Lock] = {}


def _redis_credentials() -> tuple[str, str] | None:
    url = (
        os.environ.get("UPSTASH_REDIS_REST_URL")
        or os.environ.get("KV_REST_API_URL")
        or os.environ.get("REDIS_REST_URL")
    )
    token = (
        os.environ.get("UPSTASH_REDIS_REST_TOKEN")
        or os.environ.get("KV_REST_API_TOKEN")
        or os.environ.get("REDIS_REST_TOKEN")
    )
    if bool(url) != bool(token):
        raise RuntimeError(
            "Both the Redis REST URL and token must be configured."
        )
    if url and token:
        return url.rstrip("/"), token
    if os.environ.get("VERCEL") == "1":
        raise RuntimeError(
            "Multiplayer storage is not configured. Connect a Redis database "
            "and add its REST URL and token to the Vercel project."
        )
    return None


def _redis_request(url: str, token: str, command: tuple[object, ...]) -> object:
    request = urllib.request.Request(
        url,
        data=json.dumps([str(part) for part in command]).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"Shared multiplayer storage returned HTTP {exc.code}."
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("Could not reach shared multiplayer storage.") from exc
    if "error" in result:
        raise RuntimeError(f"Shared multiplayer storage error: {result['error']}")
    return result.get("result")


async def _redis_command(*command: object) -> object:
    credentials = _redis_credentials()
    if credentials is None:
        raise RuntimeError("Redis is not configured.")
    url, token = credentials
    return await asyncio.to_thread(_redis_request, url, token, command)


def _room_key(code: str) -> str:
    return f"crashout:room:{code}"


def _version_key(code: str) -> str:
    return f"crashout:room:{code}:version"


def _lock_key(code: str) -> str:
    return f"crashout:room:{code}:lock"


async def create_room(room: MatchSession) -> bool:
    payload = room.to_json()
    if _redis_credentials() is None:
        if room.code in _local_rooms:
            return False
        _local_rooms[room.code] = payload
        _local_versions[room.code] = 1
        return True

    created = await _redis_command(
        "SET",
        _room_key(room.code),
        payload,
        "EX",
        ROOM_TTL_SECONDS,
        "NX",
    )
    if created != "OK":
        return False
    try:
        await _redis_command(
            "SET", _version_key(room.code), 1, "EX", ROOM_TTL_SECONDS
        )
    except RuntimeError:
        await _redis_command("DEL", _room_key(room.code))
        raise
    return True


async def load_room(code: str) -> MatchSession | None:
    if _redis_credentials() is None:
        payload = _local_rooms.get(code)
    else:
        payload = await _redis_command("GET", _room_key(code))
    if payload is None:
        return None
    if not isinstance(payload, str):
        raise RuntimeError("Shared multiplayer storage returned invalid room data.")
    return MatchSession.from_json(payload)


async def save_room(room: MatchSession) -> None:
    payload = room.to_json()
    if _redis_credentials() is None:
        _local_rooms[room.code] = payload
        _local_versions[room.code] = _local_versions.get(room.code, 0) + 1
        return
    await _redis_command(
        "SET",
        _room_key(room.code),
        payload,
        "EX",
        ROOM_TTL_SECONDS,
    )
    await _redis_command("INCR", _version_key(room.code))
    await _redis_command("EXPIRE", _version_key(room.code), ROOM_TTL_SECONDS)


async def room_version(code: str) -> int:
    if _redis_credentials() is None:
        return _local_versions.get(code, 0)
    version = await _redis_command("GET", _version_key(code))
    return int(version or 0)


@asynccontextmanager
async def room_lock(code: str) -> AsyncIterator[None]:
    if _redis_credentials() is None:
        lock = _local_locks.setdefault(code, asyncio.Lock())
        async with lock:
            yield
        return

    key = _lock_key(code)
    lock_token = secrets.token_urlsafe(16)
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        acquired = await _redis_command(
            "SET", key, lock_token, "NX", "PX", LOCK_TTL_MS
        )
        if acquired == "OK":
            break
        if time.monotonic() >= deadline:
            raise TimeoutError("This room is busy. Please try that action again.")
        await asyncio.sleep(0.1)

    try:
        yield
    finally:
        await _redis_command("EVAL", _LOCK_RELEASE_SCRIPT, 1, key, lock_token)
