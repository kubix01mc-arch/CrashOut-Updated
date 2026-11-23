"""FastAPI HTTP + WebSocket host for Crash Out browser multiplayer."""

from __future__ import annotations

import asyncio
import re
import socket
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from CrashOut_Resources import (
    DECK_SIZE,
    DEFAULT_POWER_POINTS,
    DEFAULT_STARTING_HP,
    HP_MAX,
    HP_MIN,
    MatchSettings,
    PLAYER_COUNT_MAX,
    clamp_deck_size,
)
from crash_out_pixel_bg import wallpaper_png_bytes
from crash_out_themes import (
    DEFAULT_FONT_PATH,
    active_theme,
    apply_theme_by_name,
    randomize_theme,
    reset_theme,
    restore_theme_preference,
    theme_names,
    theme_to_dict,
)
from server.session import MatchSession
from server.storage import (
    create_room,
    load_room,
    room_lock,
    room_version,
    save_room,
)

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"

app = FastAPI(title="Crash Out Browser")
ROOM_POLL_INTERVAL_SECONDS = 1.0


@app.on_event("startup")
def _on_startup() -> None:
    restore_theme_preference()


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


@app.get("/api/host-info")
def host_info() -> dict[str, Any]:
    return {
        "lan_ip": lan_ip(),
        "hint": "Players connect to this server address and join with the six-digit code.",
    }


def _theme_payload() -> dict[str, Any]:
    theme = active_theme()
    return {
        "theme": theme_to_dict(theme),
        "names": theme_names(),
    }


@app.get("/api/theme")
def get_theme() -> dict[str, Any]:
    return _theme_payload()


@app.post("/api/theme")
def post_theme(body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    action = str(body.get("action") or "").strip().lower()
    if action == "random":
        randomize_theme()
    elif action == "reset":
        reset_theme()
    elif action == "pick":
        apply_theme_by_name(str(body.get("name") or ""))
    return _theme_payload()


@app.get("/api/wallpaper")
def wallpaper(w: int = 960, h: int = 700, tint: str | None = None) -> Response:
    theme = active_theme()
    try:
        png = wallpaper_png_bytes(
            theme, min(960, max(64, w)), min(540, max(64, h)), tint=tint
        )
    except Exception:
        return Response(status_code=204)
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/font")
def font_file() -> FileResponse:
    path = active_theme().font_path or DEFAULT_FONT_PATH
    if path is None or not Path(path).exists():
        path = DEFAULT_FONT_PATH
    return FileResponse(path, media_type="font/ttf")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


if WEB.exists():
    app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


async def _run_bot_turns(code: str) -> None:
    safety = 0
    while safety < 24:
        await asyncio.sleep(0.65)
        async with room_lock(code):
            room = await load_room(code)
            if room is None or not room.bot_should_act():
                return
            room.run_one_bot_turn()
            await save_room(room)
        safety += 1


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    room_code: str | None = None
    token: str | None = None
    last_version = 0
    ready = asyncio.Event()
    send_lock = asyncio.Lock()

    async def send(payload: dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_json(payload)

    async def process_message(msg: dict[str, Any]) -> None:
        nonlocal room_code, token, last_version
        action = str(msg.get("action") or "")
        try:
            if action == "create":
                player_count = int(msg.get("player_count") or 2)
                if bool(msg.get("vs_bot")) or player_count == 1:
                    player_count = 1
                player_count = max(1, min(PLAYER_COUNT_MAX, player_count))
                starting_hp = int(msg.get("starting_hp") or DEFAULT_STARTING_HP)
                starting_hp = max(HP_MIN, min(HP_MAX, starting_hp))
                power_points = int(msg.get("power_points") or DEFAULT_POWER_POINTS)
                deck_size = clamp_deck_size(int(msg.get("deck_size") or DECK_SIZE))

                room = None
                seat = None
                for _ in range(20):
                    candidate = MatchSession()
                    candidate.settings = MatchSettings(
                        player_count,
                        starting_hp,
                        power_points,
                        deck_size,
                    )
                    candidate_seat = candidate.join(
                        str(msg.get("name") or "Host"),
                        preferred_seat=0,
                    )
                    candidate.host_token = candidate_seat.token
                    if candidate.vs_bot:
                        candidate.start_craft(candidate.host_token)
                    if await create_room(candidate):
                        room = candidate
                        seat = candidate_seat
                        break
                if room is None or seat is None:
                    raise RuntimeError("Could not create a unique room. Try again.")

                room_code = room.code
                token = seat.token
                last_version = await room_version(room_code)
                await send(
                    {
                        "type": "joined",
                        "token": token,
                        "host_token": room.host_token,
                        "seat": seat.seat,
                        "code": room.code,
                        "state": room.view_for(token),
                    }
                )
                ready.set()
                return

            if action == "join":
                code = str(msg.get("code") or "").strip()
                if re.fullmatch(r"\d{6}", code) is None:
                    raise ValueError("Enter the six-digit room code.")
                async with room_lock(code):
                    room = await load_room(code)
                    if room is None:
                        raise ValueError("Room not found. Check the code.")
                    if room.vs_bot:
                        raise RuntimeError("That room is vs bot — create your own.")
                    seat = room.join(str(msg.get("name") or "Player"))
                    await save_room(room)
                    state = room.view_for(seat.token)
                    last_version = await room_version(code)

                room_code = code
                token = seat.token
                await send(
                    {
                        "type": "joined",
                        "token": token,
                        "host_token": None,
                        "seat": seat.seat,
                        "code": code,
                        "state": state,
                    }
                )
                ready.set()
                return

            if action == "resume":
                code = str(msg.get("code") or "").strip()
                resume_token = str(msg.get("token") or "")
                if re.fullmatch(r"\d{6}", code) is None or not resume_token:
                    raise ValueError("Saved room information is invalid.")
                room = await load_room(code)
                if room is None:
                    raise ValueError("That room has expired or no longer exists.")
                seat = room.seat_by_token(resume_token)
                if seat is None:
                    raise PermissionError("That saved player seat is no longer valid.")

                room_code = code
                token = resume_token
                last_version = await room_version(code)
                await send(
                    {
                        "type": "joined",
                        "token": token,
                        "host_token": room.host_token if token == room.host_token else None,
                        "seat": seat.seat,
                        "code": code,
                        "state": room.view_for(token),
                    }
                )
                ready.set()
                return

            if action == "ping":
                await send({"type": "pong"})
                return

            if room_code is None or token is None:
                raise RuntimeError("Join or create a room first.")

            async with room_lock(room_code):
                room = await load_room(room_code)
                if room is None:
                    raise ValueError("That room has expired or no longer exists.")

                if action == "set_settings":
                    room.set_settings(
                        player_count=int(msg["player_count"]),
                        starting_hp=int(msg["starting_hp"]),
                        power_points=int(msg["power_points"]),
                        deck_size=int(msg["deck_size"]),
                        host_token=str(msg.get("host_token") or ""),
                    )
                elif action == "start_craft":
                    room.start_craft(str(msg.get("host_token") or ""))
                elif action == "craft":
                    room.craft_next(
                        token,
                        damage=int(msg.get("damage") or 0),
                        steals=bool(msg.get("steals")),
                        heavy_hit=bool(msg.get("heavy_hit")),
                        shields=bool(msg.get("shields")),
                        poisons=bool(msg.get("poisons")),
                        exordia=bool(msg.get("exordia")),
                        lava=bool(msg.get("lava")),
                        reaper=bool(msg.get("reaper")),
                        vampire=bool(msg.get("vampire")),
                        cure=bool(msg.get("cure")),
                        freeze=bool(msg.get("freeze")),
                        gamble=bool(msg.get("gamble")),
                        lullaby=bool(msg.get("lullaby")),
                        smoke=bool(msg.get("smoke")),
                    )
                elif action == "finish_craft":
                    room.finish_craft(token)
                elif action == "play_card":
                    room.play_card(token, int(msg["card_id"]))
                elif action == "choose_target":
                    room.choose_target(token, int(msg["target"]))
                elif action == "cancel_pending":
                    room.cancel_pending(token)
                else:
                    raise ValueError(f"Unknown action: {action}")
                await save_room(room)

            if action in ("finish_craft", "choose_target"):
                await _run_bot_turns(room_code)
        except Exception as exc:
            error_action = (
                "resume_rejected"
                if action == "resume" and isinstance(exc, (ValueError, PermissionError))
                else action
            )
            await send(
                {
                    "type": "error",
                    "action": error_action,
                    "message": str(exc),
                }
            )

    async def receive_messages() -> None:
        while True:
            message = await websocket.receive_json()
            if not isinstance(message, dict):
                await send({"type": "error", "message": "Invalid message."})
                continue
            await process_message(message)

    async def watch_room() -> None:
        nonlocal last_version
        while True:
            await asyncio.sleep(ROOM_POLL_INTERVAL_SECONDS)
            if not ready.is_set() or room_code is None or token is None:
                continue
            version = await room_version(room_code)
            if version == last_version:
                continue
            room = await load_room(room_code)
            if room is None:
                await send(
                    {
                        "type": "error",
                        "action": "resume_rejected",
                        "message": "That room has expired or no longer exists.",
                    }
                )
                await websocket.close(code=4004)
                return
            await send({"type": "state", "state": room.view_for(token)})
            last_version = version

    receiver = asyncio.create_task(receive_messages())
    watcher = asyncio.create_task(watch_room())
    try:
        done, pending = await asyncio.wait(
            (receiver, watcher),
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in done:
            try:
                task.result()
            except WebSocketDisconnect:
                pass
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    finally:
        for task in (receiver, watcher):
            if not task.done():
                task.cancel()
        await asyncio.gather(receiver, watcher, return_exceptions=True)
