"""Shared match storage for Vercel, with an in-memory local development mode."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import AsyncIterator

from crash_out_leaderboard import LeaderboardStore
from crash_out_survival_draft import SurvivalDraftStore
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
_local_survival_store = SurvivalDraftStore()
_local_leaderboard_store = LeaderboardStore()
_BALANCE_CHANGE_SCRIPT = (
    "local balance = redis.call('GET', KEYS[1]) "
    "if not balance then balance = tonumber(ARGV[1]) "
    "else balance = tonumber(balance) end "
    "local updated = balance + tonumber(ARGV[2]) "
    "if updated < 0 then return -1 end "
    "redis.call('SET', KEYS[1], updated) return updated"
)
_LEADERBOARD_RECORD_SCRIPT = """
if not redis.call('SET', KEYS[1], '1', 'NX', 'EX', 315360000) then
  return 0
end
for i = 1, #ARGV, 8 do
  local player_key = ARGV[i]
  redis.call('SADD', KEYS[2], player_key)
  redis.call('HSET', player_key, 'name', ARGV[i + 1])
  for j = 2, 6, 2 do
    redis.call('HINCRBY', player_key, ARGV[i + j], tonumber(ARGV[i + j + 1]))
  end
end
return 1
"""
_LEADERBOARD_PLAYERS_KEY = "crashout:leaderboard:players"


def _leaderboard_player_key(name: str) -> str:
    name_key = " ".join(name.split()).casefold()
    if not name_key:
        raise ValueError("Leaderboard player name cannot be empty.")
    digest = hashlib.sha256(name_key.encode("utf-8")).hexdigest()
    return f"crashout:leaderboard:player:{digest}"


async def record_leaderboard_match(
    records: list[dict[str, object]],
    *,
    teams: bool,
    match_id: str,
) -> None:
    if not match_id:
        raise ValueError("Leaderboard match id cannot be empty.")
    prefix = "team" if teams else "solo"
    win_field = f"{prefix}_wins"
    kill_field = f"{prefix}_kills"
    damage_field = f"{prefix}_damage"
    grouped: dict[str, tuple[str, bool, int, int]] = {}
    for record in records:
        name = " ".join(str(record.get("name") or "").split())[:20]
        name_key = name.casefold()
        if not name_key:
            continue
        won = bool(record.get("won"))
        kills = max(0, int(record.get("kills") or 0))
        damage = max(0, int(record.get("damage") or 0))
        previous = grouped.get(name_key)
        if previous is None:
            grouped[name_key] = (name, won, kills, damage)
        else:
            grouped[name_key] = (
                name,
                previous[1] or won,
                previous[2] + kills,
                previous[3] + damage,
            )
    if not grouped:
        return

    if _redis_credentials() is None:
        await asyncio.to_thread(
            _local_leaderboard_store.record_match,
            [
                (name, won, kills, damage)
                for name, won, kills, damage in grouped.values()
            ],
            teams=teams,
            match_id=match_id,
        )
        return

    match_digest = hashlib.sha256(match_id.encode("utf-8")).hexdigest()
    arguments: list[object] = []
    for name_key, (name, won, kills, damage) in grouped.items():
        arguments.extend(
            (
                _leaderboard_player_key(name),
                name,
                win_field,
                int(won),
                kill_field,
                kills,
                damage_field,
                damage,
            )
        )
    await _redis_command(
        "EVAL",
        _LEADERBOARD_RECORD_SCRIPT,
        2,
        f"crashout:leaderboard:match:{match_digest}",
        _LEADERBOARD_PLAYERS_KEY,
        *arguments,
    )


async def get_leaderboard_entries(metric: str) -> list[dict[str, object]]:
    metric_fields = {
        "wins": ("solo_wins", "team_wins"),
        "kills": ("solo_kills", "team_kills"),
        "damage": ("solo_damage", "team_damage"),
    }
    if metric not in metric_fields:
        raise ValueError(f"Unknown leaderboard metric: {metric}")
    if _redis_credentials() is None:
        entries = await asyncio.to_thread(_local_leaderboard_store.entries, metric)
        return [asdict(entry) for entry in entries]

    player_keys = await _redis_command("SMEMBERS", _LEADERBOARD_PLAYERS_KEY)
    if not isinstance(player_keys, list):
        raise RuntimeError("Shared leaderboard storage returned invalid player data.")
    entries: list[dict[str, object]] = []
    for player_key in player_keys:
        if not isinstance(player_key, str):
            raise RuntimeError("Shared leaderboard storage returned an invalid player key.")
        values = await _redis_command("HGETALL", player_key)
        if not isinstance(values, list) or len(values) % 2:
            raise RuntimeError("Shared leaderboard storage returned invalid player stats.")
        row = dict(zip(values[::2], values[1::2]))
        entry: dict[str, object] = {
            "name": str(row.get("name") or ""),
            "solo_wins": int(row.get("solo_wins") or 0),
            "team_wins": int(row.get("team_wins") or 0),
            "solo_kills": int(row.get("solo_kills") or 0),
            "team_kills": int(row.get("team_kills") or 0),
            "solo_damage": int(row.get("solo_damage") or 0),
            "team_damage": int(row.get("team_damage") or 0),
        }
        entries.append(entry)
    solo_field, team_field = metric_fields[metric]
    entries.sort(
        key=lambda entry: (
            -int(entry[solo_field]) - int(entry[team_field]),
            str(entry["name"]).casefold(),
        )
    )
    return entries


def _player_balance_key(name: str) -> str:
    name_key = " ".join(name.split()).casefold()
    if not name_key:
        raise ValueError("Player name cannot be empty.")
    digest = hashlib.sha256(name_key.encode("utf-8")).hexdigest()
    return f"crashout:balance:{digest}"


async def get_player_balance(name: str, initial_balance: int = 500) -> int:
    if initial_balance < 0:
        raise ValueError("Initial balance cannot be negative.")
    key = _player_balance_key(name)
    if _redis_credentials() is None:
        return await asyncio.to_thread(
            _local_survival_store.get_or_create_balance,
            name,
            initial_balance,
        )
    await _redis_command("SET", key, initial_balance, "NX")
    balance = await _redis_command("GET", key)
    if balance is None:
        raise RuntimeError("Could not load the player's Jelly Bean balance.")
    return int(balance)


async def adjust_player_balance(name: str, change: int, initial_balance: int = 500) -> int:
    if initial_balance < 0:
        raise ValueError("Initial balance cannot be negative.")
    key = _player_balance_key(name)
    if _redis_credentials() is None:
        return await asyncio.to_thread(
            _local_survival_store.adjust_balance,
            name,
            change,
            initial_balance,
        )
    result = await _redis_command(
        "EVAL",
        _BALANCE_CHANGE_SCRIPT,
        1,
        key,
        initial_balance,
        change,
    )
    if result == -1:
        raise ValueError("Balance cannot be negative.")
    return int(result)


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
