#!/usr/bin/env python3
"""Crash Out — window (tkinter) UI."""

from __future__ import annotations

import copy
import json
import math
import os
import random
import re
import socket
import sqlite3
import subprocess
import sys
import tkinter as tk
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

PROJECT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = (
    PROJECT_DIR.parent / "Crash out"
    if PROJECT_DIR.name.casefold() == "pbl"
    else PROJECT_DIR
)
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from PIL import Image, ImageTk

    HAS_PIL = True
except ImportError:
    HAS_PIL = False

from CrashOut_Resources import (
    BOT_NAME,
    CASEOH_CHARACTER,
    DEFAULT_POWER_POINTS,
    DEFAULT_STARTING_HP,
    DECK_SIZE,
    DECK_SIZE_MAX,
    DECK_SIZE_MIN,
    FIFTH_CARD_HEAL,
    HP_MAX,
    HP_MIN,
    JUPITER_CHARACTERS,
    KREEKCRAFT_CHARACTER,
    MatchSettings,
    MAX_UNIQUE_CARDS_IN_DECK,
    OALGO_CHARACTER,
    PLAYER_COUNT_MAX,
    PP_MAX,
    PP_MIN,
    SPEED_CHARACTER,
    TURN_DELAY_MS,
    UNIQUE_CARD_FIELDS,
    apply_damage,
    apply_heal,
    ActiveBorrow,
    Card,
    Player,
    allows_duplicate_archetypes,
    archetype_taken,
    bot_choose_play,
    build_deck_export,
    can_add_heavy_hit_card,
    can_add_poison_card,
    can_add_shield_card,
    can_add_steal_card,
    can_add_vampire_card,
    can_craft_steal,
    card_is_cooling,
    check_winner,
    clamp_deck_size,
    craft_card,
    deck_has_heavy_hit,
    deck_has_poison,
    deck_has_shield,
    deck_has_steal,
    deck_has_vampire,
    default_decks_dir,
    describe_target,
    effective_card_stats,
    load_deck_file,
    make_bot_deck,
    make_random_crafted_deck,
    make_mercy_card,
    make_players_from_mixed_decks,
    make_solo_players,
    mark_card_played,
    name_for_split,
    next_alive_index,
    resolve_card,
    resolve_play,
    resolve_team_heal,
    return_expired_borrows,
    save_deck_file,
    stat_budget,
    tick_poisons_on_turn_start,
    tick_reaper_marks,
    tick_freeze_on_turn_end,
    tick_turn_cooldowns,
    unique_card_total,
    validate_deck_export,
)
from crash_out_themes import (
    CONFIG_DIR,
    active_theme,
    apply_theme_by_name,
    randomize_theme,
    reset_theme,
    restore_theme_preference,
    save_theme_preference,
    theme_names,
)
from crash_out_leaderboard import LeaderboardStore
from crash_out_pixel_bg import generate_theme_wallpaper
from crash_out_survival_draft import SurvivalDraftStore
from crash_out_sfx import (
    SFX_CARD_PICK,
    SFX_CRAFT,
    SFX_DEAL,
    SFX_DENY,
    SFX_LOSE,
    SFX_MATCH_START,
    SFX_MERCY_ADD,
    SFX_THEME_CHANGE,
    SFX_TURN_START,
    SFX_UI_CLICK,
    SFX_WIN,
    get_bgm_volume,
    play_card_play_sfx,
    play_sfx,
    set_bgm_volume,
    set_sfx_muted,
    shutdown_audio,
    start_bgm,
    stop_bgm,
)

# Playing-card style buttons: width:height = 5:7
CARD_ASPECT = 7 / 5
CARD_MIN_W = 48
CARD_MAX_W = 200
CARD_GAP_MIN = 6
TARGET_MIN = 100
TARGET_MAX = 200
LOG_CLOSE_SIZE = 40
PREVIEW_CARD_W = 168
DECK_MINI_W = 78
UNIQUE_PICK_W = 120
UNIQUE_PICK_H = 168
PLAYER_ROLL_DURATION_MS = 3000
PLAYER_ROLL_REVEAL_MS = 2000
PLAYER_ROLL_MAX_STEPS = 30
BOT_ICON_PATH = PROJECT_ROOT / "assets" / "bot_icon.png"
VERCEL_MULTIPLAYER_URL = "https://test-mnh8esxt6-kubix01mc-archs-projects.vercel.app"
ZOMBIES_MODE = "Zombie Tower"
SURVIVAL_DRAFT_MODE = "Survival Draft"
ZOMBIE_BASE_HEALTH = 500
ZOMBIE_HEALTH_PER_WAVE = 50
ZOMBIE_BASE_ATTACK_DAMAGE = 50
ZOMBIE_DAMAGE_PER_WAVE = 10
JUPITER_ROLE_PERKS = {
    CASEOH_CHARACTER: "Deals 2x damage",
    OALGO_CHARACTER: "Takes half damage (2x defence)",
    SPEED_CHARACTER: "Starts with 2x HP",
    KREEKCRAFT_CHARACTER: "Gets 2 extra unique cards",
}
STATUS_ICON_FILES = {
    "stunned": "stunned.png",
    "smoke": "smoke.png",
    "shield": "shield.png",
    "lava": "lava.png",
    "poison": "poison.png",
    "reaper": "reaper.png",
    "vampire": "vampire.png",
}
STATUS_ICON_SIZE = 28


def _status_item_width(player: Player, status: str) -> int:
    if status == "frozen":
        label = f"FROZEN ({player.freeze_skip_turns})"
        return max(48, len(label) * 6)
    return STATUS_ICON_SIZE + 4


UPDATE_HISTORY = (
    (
        "Update 1",
        (
            "Removed Joker and Cloak cards.",
            "Freeze lasts 3 turns, does not stack, and no longer skips the frozen player's turn.",
            "While frozen, a player can use cards; damage dealt or received and healing are halved.",
            "Freeze cannot be used while the player has a lava-marked card.",
            "Shield does not activate or block damage while its owner is frozen.",
            "Shield cards no longer heal.",
        ),
    ),
    (
        "Update 2",
        (
            "Activating cheats equips a one-card Gun deck that deals 1000 damage "
            "through shields; Gun knockouts show womp womp.",
        ),
    ),
)


def format_elapsed_time(elapsed_seconds: float) -> str:
    """Format a match duration as mm:ss or hh:mm:ss."""
    total_seconds = max(0, int(elapsed_seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def player_roll_frame_delay_ms(
    started_at: float,
    step: int,
    total_steps: int,
    now: float,
) -> int:
    """Schedule each roll frame against a fixed deadline to avoid timer drift."""
    frame_at = started_at + PLAYER_ROLL_DURATION_MS * (step + 1) / (
        total_steps * 1000
    )
    return max(1, math.ceil((frame_at - now) * 1000))


def player_roll_step_count(player_count: int) -> int:
    return max(12, min(player_count * 5, PLAYER_ROLL_MAX_STEPS))


def _theme():
    return active_theme()


def _font_family() -> str:
    return _theme().font_family


def card_size_for_area(
    area_w: int,
    area_h: int,
    num_cards: int,
    *,
    pad_x: int = 12,
    pad_y: int = 12,
    columns: int | None = None,
    rows: int = 1,
) -> tuple[int, int]:
    """Fit cards in area while keeping 5:7 aspect ratio (optional grid)."""
    if num_cards <= 0 or area_w < CARD_MIN_W or area_h < CARD_MIN_W:
        return CARD_MIN_W, int(CARD_MIN_W * CARD_ASPECT)

    cols = max(1, columns if columns is not None else num_cards)
    rows = max(1, rows)
    gap = max(CARD_GAP_MIN, area_w // 80)
    vgap = gap
    avail_w = max(CARD_MIN_W, area_w - pad_x * 2 - gap * max(0, cols - 1))
    avail_h = max(CARD_MIN_W, area_h - pad_y * 2 - vgap * max(0, rows - 1))

    card_w = min(CARD_MAX_W, avail_w // cols)
    card_h = int(card_w * CARD_ASPECT)
    max_h = avail_h // rows
    if card_h > max_h:
        card_h = max_h
        card_w = int(card_h / CARD_ASPECT)

    card_w = max(CARD_MIN_W, min(CARD_MAX_W, card_w))
    card_h = int(card_w * CARD_ASPECT)
    if card_h > max_h:
        card_h = max(int(CARD_MIN_W * CARD_ASPECT), max_h)
        card_w = int(card_h / CARD_ASPECT)
    return card_w, card_h


def target_size_for_area(area_w: int, area_h: int, num_targets: int) -> tuple[int, int]:
    """Square target buttons that fit in the overlay panel."""
    if num_targets <= 0:
        return TARGET_MIN, CARD_GAP_MIN
    gap = max(CARD_GAP_MIN, area_w // 60)
    avail_w = max(TARGET_MIN, area_w - 48 - gap * max(0, num_targets - 1))
    avail_h = max(TARGET_MIN, area_h - 80)
    size = min(TARGET_MAX, avail_w // num_targets, avail_h)
    return max(TARGET_MIN, size), gap


def _shift_hex(color: str, delta: int) -> str:
    raw = color.lstrip("#")
    rgb = [max(0, min(255, int(raw[i : i + 2], 16) + delta)) for i in (0, 2, 4)]
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _pixel_scale(size: int) -> int:
    return max(2, size // 28)


def _mc_font_size(size: int) -> int:
    """Minecraft bitmap fonts stay crisp on an 8px grid."""
    return max(8, int(round(size / 8) * 8))


def _px_rect(canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, color: str) -> None:
    """Filled axis-aligned block — the only fill primitive for card art."""
    if x2 <= x1 or y2 <= y1:
        return
    canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="", width=0)


def _px_frame(canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, color: str, s: int) -> None:
    """1-block-thick rectangular border made of four rects (no outline antialiasing)."""
    s = max(1, s)
    _px_rect(canvas, x1, y1, x2, y1 + s, color)
    _px_rect(canvas, x1, y2 - s, x2, y2, color)
    _px_rect(canvas, x1, y1, x1 + s, y2, color)
    _px_rect(canvas, x2 - s, y1, x2, y2, color)


def _px_block(canvas: tk.Canvas, x: int, y: int, s: int, color: str) -> None:
    _px_rect(canvas, x, y, x + s, y + s, color)


def _px_line(
    canvas: tk.Canvas, x0: int, y0: int, x1: int, y1: int, s: int, color: str
) -> None:
    """Bresenham line as s×s pixel blocks (snapped to the scale grid)."""
    s = max(1, s)
    x0, y0 = (x0 // s) * s, (y0 // s) * s
    x1, y1 = (x1 // s) * s, (y1 // s) * s
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = s if x0 < x1 else -s
    sy = s if y0 < y1 else -s
    err = dx - dy
    x, y = x0, y0
    for _ in range((dx + dy) // s + 3):
        _px_block(canvas, x, y, s, color)
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy


def _px_disk(canvas: tk.Canvas, cx: int, cy: int, r: int, s: int, color: str) -> None:
    """Filled circle approximated on an s-pixel grid."""
    s = max(1, s)
    r = max(s, (r // s) * s)
    rr = r * r
    y = -r
    while y <= r:
        x = -r
        while x <= r:
            if x * x + y * y <= rr:
                _px_block(canvas, cx + x, cy + y, s, color)
            x += s
        y += s


def _px_ring(canvas: tk.Canvas, cx: int, cy: int, r: int, s: int, color: str) -> None:
    """1-block-thick circle outline on an s-pixel grid."""
    s = max(1, s)
    r = max(s, (r // s) * s)
    outer = r * r
    inner = max(0, r - s) ** 2
    y = -r
    while y <= r:
        x = -r
        while x <= r:
            d = x * x + y * y
            if inner < d <= outer:
                _px_block(canvas, cx + x, cy + y, s, color)
            x += s
        y += s


def _px_diamond(
    canvas: tk.Canvas, cx: int, cy: int, mark: int, s: int, fill: str, outline: str
) -> None:
    """Stepped diamond (card-back mark) built from blocks."""
    s = max(1, s)
    mark = max(s, (mark // s) * s)
    y = -mark
    while y <= mark:
        half = mark - abs(y)
        _px_rect(canvas, cx - half, cy + y, cx + half + s, cy + y + s, fill)
        y += s
    # Outline edge
    for t in range(0, mark + s, s):
        _px_block(canvas, cx - mark + t, cy - t, s, outline)
        _px_block(canvas, cx + mark - t, cy - t, s, outline)
        _px_block(canvas, cx - mark + t, cy + t, s, outline)
        _px_block(canvas, cx + mark - t, cy + t, s, outline)


def _px_arc_top(
    canvas: tk.Canvas, x1: int, y_base: int, width: int, height: int, s: int, color: str
) -> None:
    """Pixel semicircle arch (top half) for colosseum-style frames."""
    s = max(1, s)
    cx = x1 + width // 2
    cy = y_base
    rx = max(s, (width // 2 // s) * s)
    ry = max(s, (height // s) * s)
    x = -rx
    while x <= rx:
        # Ellipse: (x/rx)^2 + (y/ry)^2 <= 1, take top edge only
        xn = x / max(1, rx)
        y_off = int(ry * math.sqrt(max(0.0, 1.0 - xn * xn)))
        y_off = (y_off // s) * s
        _px_block(canvas, cx + x, cy - y_off, s, color)
        x += s


def _draw_pixel_panel(
    canvas: tk.Canvas,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    fill: str,
    accent: str,
    scale: int,
) -> None:
    """Minecraft-style beveled panel with 1-pixel corner cuts."""
    s = scale
    highlight = _shift_hex(fill, 38)
    shadow = _shift_hex(fill, -40)
    outline = _shift_hex(accent, -50)

    _px_rect(canvas, x1 + s, y1, x2 - s, y2, fill)
    _px_rect(canvas, x1, y1 + s, x2, y2 - s, fill)

    _px_rect(canvas, x1 + s, y1, x2 - s, y1 + s, outline)
    _px_rect(canvas, x1 + s, y2 - s, x2 - s, y2, outline)
    _px_rect(canvas, x1, y1 + s, x1 + s, y2 - s, outline)
    _px_rect(canvas, x2 - s, y1 + s, x2, y2 - s, outline)

    _px_rect(canvas, x1 + s, y1 + s, x2 - s, y1 + 2 * s, highlight)
    _px_rect(canvas, x1 + s, y1 + s, x1 + 2 * s, y2 - s, highlight)
    _px_rect(canvas, x1 + s, y2 - 2 * s, x2 - s, y2 - s, shadow)
    _px_rect(canvas, x2 - 2 * s, y1 + s, x2 - s, y2 - s, shadow)

    inner = 3 * s
    ix1, iy1, ix2, iy2 = x1 + inner, y1 + inner, x2 - inner, y2 - inner
    if ix2 - ix1 > 4 * s and iy2 - iy1 > 4 * s:
        _px_rect(canvas, ix1 + s, iy1, ix2 - s, iy1 + s, accent)
        _px_rect(canvas, ix1 + s, iy2 - s, ix2 - s, iy2, accent)
        _px_rect(canvas, ix1, iy1 + s, ix1 + s, iy2 - s, accent)
        _px_rect(canvas, ix2 - s, iy1 + s, ix2, iy2 - s, accent)


def _draw_neon_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    for inset, color in ((0, accent), (s, _shift_hex(accent, 40)), (2 * s, _shift_hex(accent, -35))):
        _px_frame(canvas, x1 + inset, y1 + inset, x2 - inset, y2 - inset, color, s)
    arm = 5 * s
    for px, py, dx, dy in (
        (x1 + s, y1 + s, 1, 1),
        (x2 - 2 * s, y1 + s, -1, 1),
        (x1 + s, y2 - 2 * s, 1, -1),
        (x2 - 2 * s, y2 - 2 * s, -1, -1),
    ):
        if dx > 0:
            _px_rect(canvas, px, py, px + arm, py + s, accent)
        else:
            _px_rect(canvas, px - arm + s, py, px + s, py + s, accent)
        if dy > 0:
            _px_rect(canvas, px, py, px + s, py + arm, accent)
        else:
            _px_rect(canvas, px, py - arm + s, px + s, py + s, accent)


def _draw_stone_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    s = max(2, scale)
    mortar = _shift_hex(accent, -55)
    _px_rect(canvas, x1, y1, x2, y2, mortar)
    _px_frame(canvas, x1, y1, x2, y2, _shift_hex(accent, -40), s)
    row_h = max(3, 3 * s)
    row = 0
    y = y1 + s
    while y < y2 - s:
        offset = (row % 2) * (4 * s)
        x = x1 + s + offset
        while x < x2 - s:
            bw = min(7 * s, x2 - s - x)
            bh = min(row_h - s, y2 - s - y)
            brick = _shift_hex(fill, 10 if row % 2 else -10)
            _px_rect(canvas, x, y, x + bw, y + bh, brick)
            x += 8 * s
        y += row_h
        row += 1


def _draw_ice_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, accent, s)
    frost = _shift_hex(accent, 50)
    step = max(2, 3 * s)
    d = y2 - y1
    i = x1 - d
    while i < x2 + d:
        _px_line(canvas, i, y1 + s, i + d, y2 - s, s, frost)
        i += step
    _px_rect(canvas, x1 + s, y1 + s, x2 - s, y1 + 2 * s, "#ffffff")


def _draw_lava_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, _shift_hex(accent, -30), s)
    w, h = x2 - x1, y2 - y1
    cracks = (
        (x1 + 3 * s, y1 + 4 * s, x1 + w // 2, y1 + h // 3),
        (x1 + w // 2, y1 + h // 3, x2 - 4 * s, y2 - 5 * s),
        (x1 + 5 * s, y2 - 6 * s, x2 - 6 * s, y1 + h // 2),
        (x1 + w // 3, y1 + 6 * s, x1 + 2 * w // 3, y2 - 4 * s),
    )
    for x_a, y_a, x_b, y_b in cracks:
        _px_line(canvas, x_a, y_a, x_b, y_b, s, accent)
        _px_line(canvas, x_a + s, y_a, x_b + s, y_b, s, _shift_hex(accent, 35))


def _draw_arcade_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    s = max(2, scale)
    stripe = 2 * s
    row = 0
    y = y1
    while y < y2:
        color = _shift_hex(fill, 14 if row % 2 else -14)
        _px_rect(canvas, x1, y, x2, min(y + stripe, y2), color)
        y += stripe
        row += 1
    _px_frame(canvas, x1, y1, x2, y2, accent, 2 * s)
    dot = 2 * s
    for px, py in ((x1 + dot, y1 + dot), (x2 - dot, y1 + dot), (x1 + dot, y2 - dot), (x2 - dot, y2 - dot)):
        _px_rect(canvas, px - dot, py - dot, px + dot, py + dot, accent)


def _draw_gold_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, accent, 2 * s)
    inset = 2 * s
    _px_frame(
        canvas, x1 + inset, y1 + inset, x2 - inset, y2 - inset, _shift_hex(accent, 25), s
    )
    gem = 2 * s
    for px, py in ((x1 + 3 * s, y1 + 3 * s), (x2 - 3 * s, y1 + 3 * s), (x1 + 3 * s, y2 - 3 * s), (x2 - 3 * s, y2 - 3 * s)):
        _px_rect(canvas, px - gem, py - gem, px + gem, py + gem, accent)
        _px_frame(canvas, px - gem, py - gem, px + gem, py + gem, _shift_hex(accent, 40), s)


def _draw_circuit_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, accent, s)
    step = max(3, 4 * s)
    dot = max(1, s)
    gx = x1 + 2 * s
    while gx < x2 - 2 * s:
        gy = y1 + 2 * s
        while gy < y2 - 2 * s:
            _px_rect(canvas, gx, gy, gx + dot, gy + dot, _shift_hex(accent, -15))
            gy += step
        gx += step
    mid = (y1 + y2) // 2
    _px_rect(canvas, x1 + 4 * s, mid, x2 - 4 * s, mid + s, accent)
    _px_rect(canvas, (x1 + x2) // 2, y1 + 4 * s, (x1 + x2) // 2 + s, y2 - 4 * s, accent)


def _draw_shadow_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    inset = 2 * s
    _px_frame(canvas, x1 + inset, y1 + inset, x2 - inset, y2 - inset, accent, s)
    _px_rect(
        canvas,
        x1 + inset,
        y1 + inset + 3 * s,
        x2 - inset,
        y1 + inset + 3 * s + s,
        _shift_hex(accent, -35),
    )


def _draw_crimson_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Colosseum arches + rivets (pixel arches, no arcs/ovals)."""
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, _shift_hex(accent, -40), 2 * s)
    arch_y = y1 + (y2 - y1) // 3
    step = max(6 * s, (x2 - x1) // 4)
    x = x1 + 3 * s
    while x + step < x2 - 2 * s:
        _px_arc_top(canvas, x, arch_y, step, 4 * s, s, accent)
        x += step + s
    rivet = max(s, s)
    for px, py in (
        (x1 + 3 * s, y1 + 3 * s),
        (x2 - 3 * s, y1 + 3 * s),
        (x1 + 3 * s, y2 - 3 * s),
        (x2 - 3 * s, y2 - 3 * s),
    ):
        _px_disk(canvas, px, py, rivet, max(1, s // 2) if s >= 2 else s, accent)


def _draw_ocean_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Layered stepped wave bands (no polygons)."""
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, accent, s)
    band = max(3, 3 * s)
    y = y1 + 2 * s
    row = 0
    while y < y2 - 2 * s:
        color = _shift_hex(accent, 20 if row % 2 == 0 else -25)
        amp = 2 * s if row % 2 == 0 else s
        x = x1 + 2 * s
        while x < x2 - 2 * s:
            crest = amp if ((x // s) % 4 < 2) else 0
            _px_rect(canvas, x, y + crest, min(x + 2 * s, x2 - 2 * s), y + band + crest, color)
            x += 2 * s
        y += band + s
        row += 1
    _px_rect(canvas, x1 + s, y1 + s, x2 - s, y1 + 2 * s, _shift_hex(accent, 40))


def _draw_sakura_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Pixel-rounded frame with petal dots (no ovals)."""
    s = max(2, scale)
    cut = 3 * s
    _px_rect(canvas, x1 + cut, y1, x2 - cut, y2, fill)
    _px_rect(canvas, x1, y1 + cut, x2, y2 - cut, fill)
    # Stepped corner fills (2-block chamfer + disk quarter feel)
    for cx, cy in (
        (x1 + cut, y1 + cut),
        (x2 - cut, y1 + cut),
        (x1 + cut, y2 - cut),
        (x2 - cut, y2 - cut),
    ):
        _px_disk(canvas, cx, cy, cut, s, fill)
    _px_frame(canvas, x1 + s, y1 + s, x2 - s, y2 - s, accent, s)
    petal = max(2 * s, 2 * s)
    for px, py in (
        (x1 + 4 * s, y1 + 5 * s),
        (x2 - 4 * s, y1 + 5 * s),
        (x1 + 4 * s, y2 - 5 * s),
        (x2 - 4 * s, y2 - 5 * s),
        ((x1 + x2) // 2, y1 + 4 * s),
    ):
        _px_disk(canvas, px, py, petal, s, accent)


def _draw_jazz_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Diagonal velvet stripes + gold corners (block diagonals)."""
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, accent, 2 * s)
    step = max(3, 3 * s)
    d = y2 - y1
    i = x1 - d
    stripe = _shift_hex(fill, 18)
    while i < x2 + d:
        _px_line(canvas, i, y1 + s, i + d, y2 - s, s, stripe)
        i += step
    corner = 4 * s
    for px, py, dx, dy in (
        (x1 + 2 * s, y1 + 2 * s, 1, 1),
        (x2 - 2 * s - s, y1 + 2 * s, -1, 1),
        (x1 + 2 * s, y2 - 2 * s - s, 1, -1),
        (x2 - 2 * s - s, y2 - 2 * s - s, -1, -1),
    ):
        if dx > 0:
            _px_rect(canvas, px, py, px + corner, py + s, accent)
        else:
            _px_rect(canvas, px - corner + s, py, px + s, py + s, accent)
        if dy > 0:
            _px_rect(canvas, px, py, px + s, py + corner, accent)
        else:
            _px_rect(canvas, px, py - corner + s, px + s, py + s, accent)


def _draw_toxic_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Hazard chevron bars as stepped pixel triangles."""
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, accent, s)
    band = max(3, 3 * s)
    for side_y in (y1 + 2 * s, y2 - 2 * s - band):
        x = x1 + 2 * s
        flip = 0
        while x < x2 - 2 * s:
            color = accent if flip % 2 == 0 else _shift_hex(fill, -20)
            # Build chevron from horizontal slices (peak at top)
            for step_i in range(0, band, s):
                t = step_i // s
                half = t * s
                mid = x + band
                _px_rect(
                    canvas,
                    mid - half,
                    side_y + band - step_i - s,
                    mid + half + s,
                    side_y + band - step_i,
                    color,
                )
            x += band
            flip += 1
    mid = (y1 + y2) // 2
    _px_rect(canvas, x1 + 3 * s, mid - s, x2 - 3 * s, mid + s, accent)


def _draw_solar_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Sunburst rays from center (pixel lines + disk core)."""
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, accent, 2 * s)
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    radius = min(x2 - x1, y2 - y1) // 2 - 2 * s
    for i in range(12):
        ang = i * math.pi / 6
        x_b = cx + int(math.cos(ang) * radius)
        y_b = cy + int(math.sin(ang) * radius)
        _px_line(canvas, cx, cy, x_b, y_b, s, _shift_hex(accent, -20 if i % 2 else 20))
    core = 3 * s
    _px_disk(canvas, cx, cy, core, s, accent)
    _px_ring(canvas, cx, cy, core + s, s, _shift_hex(accent, 40))


def _draw_aurora_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Stepped ribbon bands (no smooth curves)."""
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, accent, s)
    ribbons = (
        (_shift_hex(accent, 30), y1 + (y2 - y1) // 4),
        (accent, y1 + (y2 - y1) // 2),
        (_shift_hex(accent, -30), y1 + 3 * (y2 - y1) // 4),
    )
    for color, base_y in ribbons:
        x = x1 + 2 * s
        phase = 0
        while x <= x2 - 2 * s:
            y = base_y + (2 * s if phase % 2 == 0 else -2 * s)
            _px_rect(canvas, x, y, min(x + 3 * s, x2 - 2 * s), y + s, color)
            x += 3 * s
            phase += 1
    _px_frame(canvas, x1 + 2 * s, y1 + 2 * s, x2 - 2 * s, y2 - 2 * s, _shift_hex(accent, 25), s)


def _draw_ruins_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Weathered pillars + cracked lintel (pixel cracks)."""
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    _px_frame(canvas, x1, y1, x2, y2, _shift_hex(accent, -30), s)
    _px_rect(canvas, x1 + 2 * s, y1 + 2 * s, x2 - 2 * s, y1 + 5 * s, _shift_hex(fill, 15))
    _px_frame(canvas, x1 + 2 * s, y1 + 2 * s, x2 - 2 * s, y1 + 5 * s, accent, s)
    pillar_w = max(3, 3 * s)
    gap = max(4, (x2 - x1 - 4 * s - 3 * pillar_w) // 2)
    px = x1 + 3 * s
    for _ in range(3):
        _px_rect(canvas, px, y1 + 5 * s, px + pillar_w, y2 - 3 * s, _shift_hex(fill, -12))
        _px_frame(canvas, px, y1 + 5 * s, px + pillar_w, y2 - 3 * s, accent, s)
        px += pillar_w + gap
    _px_line(canvas, x1 + 4 * s, y2 - 5 * s, x2 - 6 * s, y2 - 4 * s, s, accent)
    _px_line(canvas, x1 + 6 * s, y1 + 8 * s, x1 + 10 * s, y1 + 12 * s, s, _shift_hex(accent, -20))


def _draw_void_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Concentric pixel rings + star dots."""
    s = max(2, scale)
    _px_rect(canvas, x1, y1, x2, y2, fill)
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    for ring in (8 * s, 5 * s, 3 * s):
        _px_ring(canvas, cx, cy, ring, s, accent)
    star = max(1, s)
    for px, py in (
        (x1 + 3 * s, y1 + 3 * s),
        (x2 - 3 * s, y1 + 4 * s),
        (x1 + 4 * s, y2 - 4 * s),
        (x2 - 4 * s, y2 - 3 * s),
        (x1 + 6 * s, (y1 + y2) // 2),
        (x2 - 6 * s, (y1 + y2) // 2),
    ):
        _px_rect(canvas, px - star, py - star, px + star, py + star, _shift_hex(accent, 30))


def _draw_candy_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Scalloped border + polka dots (pixel disks only)."""
    s = max(2, scale)
    _px_rect(canvas, x1 + s, y1 + s, x2 - s, y2 - s, fill)
    r = 2 * s
    x = x1 + s
    while x < x2 - s:
        _px_disk(canvas, x + r, y1 + r, r, s, accent)
        _px_disk(canvas, x + r, y2 - r, r, s, accent)
        x += 2 * r
    y = y1 + s
    while y < y2 - s:
        _px_disk(canvas, x1 + r, y + r, r, s, accent)
        _px_disk(canvas, x2 - r, y + r, r, s, accent)
        y += 2 * r
    _px_rect(canvas, x1 + 2 * s, y1 + 2 * s, x2 - 2 * s, y2 - 2 * s, fill)
    _px_frame(canvas, x1 + 2 * s, y1 + 2 * s, x2 - 2 * s, y2 - 2 * s, _shift_hex(accent, 20), s)
    dot = max(2, 2 * s)
    for px, py in (
        (x1 + 6 * s, y1 + 7 * s),
        (x2 - 6 * s, y1 + 9 * s),
        (x1 + 7 * s, y2 - 8 * s),
        (x2 - 7 * s, y2 - 7 * s),
        ((x1 + x2) // 2, (y1 + y2) // 2),
    ):
        _px_disk(canvas, px, py, dot, s, _shift_hex(accent, -15))


def _draw_village_card(
    canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, fill: str, accent: str, scale: int
) -> None:
    """Side-view Minecraft grass block: jagged green top + speckled dirt body."""
    s = max(2, scale)
    # Classic grass-block palette (tinted toward theme fill/accent)
    grass_hi = _shift_hex(fill, 40) if fill else "#7cfc00"
    grass_mid = fill if fill else "#4caf50"
    grass_lo = _shift_hex(fill, -25) if fill else "#2e7d32"
    dirt_hi = _shift_hex(accent, 28) if accent else "#c4a484"
    dirt_mid = accent if accent else "#8d6e4c"
    dirt_lo = _shift_hex(accent, -30) if accent else "#5d4037"
    dirt_red = _shift_hex(accent, -10) if accent else "#6d4c3d"
    stone = "#8a8a8a"
    outline = _shift_hex(dirt_lo, -20)

    w = max(1, x2 - x1)
    h = max(1, y2 - y1)
    # ~16px logical columns like a Minecraft block face
    cols = 16
    rows = 16
    cell_w = max(1, w // cols)
    cell_h = max(1, h // rows)

    def cell(cx: int, cy: int, color: str) -> None:
        px = x1 + cx * cell_w
        py = y1 + cy * cell_h
        # Stretch last row/col to cover rounding leftover
        pw = (x2 - px) if cx == cols - 1 else cell_w
        ph = (y2 - py) if cy == rows - 1 else cell_h
        canvas.create_rectangle(px, py, px + pw, py + ph, fill=color, outline="", width=0)

    # Jagged grass fringe pattern (row depths) — like the reference block
    grass_depth = [3, 4, 3, 2, 4, 3, 4, 3, 2, 4, 3, 4, 2, 3, 4, 3]
    dirt_noise = (
        0, 1, 2, 0, 3, 1, 0, 2, 1, 0, 3, 2, 0, 1, 2, 0,
        1, 0, 3, 2, 0, 1, 2, 0, 3, 1, 0, 2, 1, 0, 3, 2,
        2, 3, 0, 1, 2, 0, 3, 1, 0, 2, 1, 3, 0, 2, 1, 0,
        0, 2, 1, 3, 0, 2, 1, 0, 2, 0, 3, 1, 2, 0, 1, 3,
        1, 0, 2, 0, 3, 1, 0, 2, 3, 1, 0, 2, 0, 1, 2, 0,
        3, 1, 0, 2, 1, 0, 2, 3, 0, 1, 2, 0, 1, 3, 0, 2,
        0, 2, 3, 1, 0, 2, 1, 0, 2, 0, 1, 3, 2, 0, 1, 0,
        2, 0, 1, 0, 2, 3, 0, 1, 0, 2, 1, 0, 3, 2, 0, 1,
        1, 3, 0, 2, 1, 0, 2, 0, 1, 3, 0, 2, 1, 0, 2, 0,
        0, 1, 2, 0, 3, 1, 0, 2, 0, 1, 2, 3, 0, 1, 0, 2,
        2, 0, 1, 3, 0, 2, 1, 0, 2, 0, 1, 0, 2, 3, 1, 0,
        0, 2, 0, 1, 2, 0, 3, 1, 0, 2, 3, 0, 1, 2, 0, 1,
        1, 0, 2, 0, 1, 3, 0, 2, 1, 0, 2, 1, 0, 2, 3, 0,
    )
    dirt_tones = (dirt_mid, dirt_hi, dirt_lo, dirt_red)
    # Sparse pebble positions (col, row) in dirt area
    pebbles = {(2, 7), (5, 9), (9, 6), (12, 11), (4, 13), (14, 8), (7, 12), (11, 14)}

    for cy in range(rows):
        for cx in range(cols):
            depth = grass_depth[cx % len(grass_depth)]
            if cy < depth:
                # Grass: lighter on top row, mid/dark toward fringe
                if cy == 0:
                    color = grass_hi
                elif cy == depth - 1:
                    color = grass_lo
                else:
                    color = grass_mid if (cx + cy) % 2 == 0 else grass_hi
            else:
                if (cx, cy) in pebbles:
                    color = stone
                else:
                    idx = dirt_noise[((cy * cols) + cx) % len(dirt_noise)]
                    color = dirt_tones[idx]
            cell(cx, cy, color)

    # Soft block outline
    _px_frame(canvas, x1, y1, x2, y2, outline, max(1, s))


_CARD_FRAME_DRAWERS = {
    "pixel": _draw_pixel_panel,
    "neon": _draw_neon_card,
    "stone": _draw_stone_card,
    "ice": _draw_ice_card,
    "lava": _draw_lava_card,
    "arcade": _draw_arcade_card,
    "gold": _draw_gold_card,
    "circuit": _draw_circuit_card,
    "shadow": _draw_shadow_card,
    "crimson": _draw_crimson_card,
    "ocean": _draw_ocean_card,
    "sakura": _draw_sakura_card,
    "jazz": _draw_jazz_card,
    "toxic": _draw_toxic_card,
    "solar": _draw_solar_card,
    "aurora": _draw_aurora_card,
    "ruins": _draw_ruins_card,
    "void": _draw_void_card,
    "candy": _draw_candy_card,
    "village": _draw_village_card,
}


def _draw_card_frame(
    canvas: tk.Canvas,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    fill: str,
    accent: str,
    scale: int,
) -> None:
    style = _theme().card_style
    drawer = _CARD_FRAME_DRAWERS.get(style, _draw_pixel_panel)
    drawer(canvas, x1, y1, x2, y2, fill, accent, scale)


def _draw_bloom(
    canvas: tk.Canvas,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    accent: str,
    scale: int,
) -> None:
    """Layered pixel halos that suggest bloom without alpha compositing."""
    for distance, shade in ((3, -42), (2, -24), (1, -8)):
        inset = distance * scale
        canvas.create_rectangle(
            x1 - inset,
            y1 - inset,
            x2 + inset,
            y2 + inset,
            outline=_shift_hex(accent, shade),
            width=max(1, scale),
        )


class RoundedCardButton(tk.Canvas):
    """Clickable pixel-art card face (5:7 aspect ratio)."""

    FLIP_STEPS = 10
    FLIP_FRAME_MS = 16

    def __init__(
        self,
        parent: tk.Misc,
        card: Card,
        *,
        command=None,
        disabled: bool = False,
        selected: bool = False,
        width: int = CARD_MIN_W,
        height: int | None = None,
        flip_on_hover: bool = False,
    ) -> None:
        height = height or int(width * CARD_ASPECT)
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=_theme().screen_bg,
            highlightthickness=0,
            bd=0,
            cursor="arrow" if disabled or command is None else "hand2",
        )
        self.card = card
        self.command = command
        self.disabled = disabled
        self.selected = selected
        self.flip_on_hover = self._is_unique_card(card)
        self._hover = False
        self._detail_popup: tk.Toplevel | None = None
        self._width = width
        self._height = height
        # 0.0 = face-down back, 1.0 = face-up front
        self._flip_t = 1.0
        self._flip_job: str | None = None
        self._flip_target = self._flip_t
        self._draw()
        # Hover always for flip mode; clicks only when playable
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Motion>", self._on_motion)
        if not disabled and command is not None:
            self.bind("<Button-1>", self._on_click)

    @staticmethod
    def _is_unique_card(card: Card) -> bool:
        return any(
            getattr(card, field, False)
            for field in (
                "steals",
                "heavy_hit",
                "shields",
                "poisons",
                "lava",
                "reaper",
                "vampire",
                "cure",
                "freeze",
                "gamble",
                "lullaby",
                "smoke",
            )
        )

    def set_size(self, width: int, height: int) -> None:
        width = max(CARD_MIN_W, width)
        height = max(int(CARD_MIN_W * CARD_ASPECT), height)
        if width == self._width and height == self._height:
            return
        self._width = width
        self._height = height
        self.configure(width=width, height=height)
        self._draw()

    def set_card(self, card: Card, *, disabled: bool | None = None) -> None:
        self.card = card
        self.flip_on_hover = self._is_unique_card(card)
        self._flip_t = 1.0
        if disabled is not None:
            self.disabled = disabled
            self.configure(cursor="arrow" if self.disabled or self.command is None else "hand2")
        self._draw()

    def _font(self, ratio: float, minimum: int = 8) -> tuple[str, int, str]:
        size = _mc_font_size(max(minimum, int(min(self._width, self._height) * ratio)))
        return (_font_family(), size, "bold")

    def _font_regular(self, ratio: float, minimum: int = 8) -> tuple[str, int]:
        size = _mc_font_size(max(minimum, int(min(self._width, self._height) * ratio)))
        return (_font_family(), size)

    def _fill_colors(self) -> tuple[str, str, str]:
        art = _theme().cards
        if self.disabled:
            return art.disabled
        if self.selected:
            return art.selected
        if self.card.heal_any:
            return art.heal
        if self.card.heavy_hit:
            return art.heavy_hit
        if self.card.steals:
            return art.steal
        if self.card.shields:
            return art.selected
        if self.card.poisons:
            return art.poison
        if self.card.reaper:
            return ("#2b0f1a", "#ff5b7a", "#fbe7ef")
        if self.card.vampire:
            return ("#260d16", "#d9345b", "#fff0f3")
        if self.card.cure:
            return ("#0d2d1f", "#7cf2b7", "#e8fff5")
        if self.card.freeze:
            return ("#143547", "#70d9ff", "#e8faff")
        if self.card.gamble:
            return ("#3a2208", "#ffc14a", "#fff4d6")
        if self.card.lullaby:
            return ("#241b3d", "#b99cff", "#f3efff")
        if self.card.smoke:
            return ("#34383f", "#c5d0dc", "#f1f5f9")
        if self.card.roulette:
            return ("#321632", "#ff66c4", "#fff0fa")
        return art.normal

    def _cancel_flip(self) -> None:
        if self._flip_job is not None:
            try:
                self.after_cancel(self._flip_job)
            except tk.TclError:
                pass
            self._flip_job = None

    def _animate_flip_to(self, target: float) -> None:
        self._flip_target = 1.0 if target >= 0.5 else 0.0
        self._cancel_flip()
        if not self.flip_on_hover:
            self._flip_t = self._flip_target
            self._draw()
            return

        def step() -> None:
            self._flip_job = None
            diff = self._flip_target - self._flip_t
            if abs(diff) < 0.04:
                self._flip_t = self._flip_target
                self._draw()
                return
            self._flip_t += diff / max(2, self.FLIP_STEPS // 2)
            self._draw()
            self._flip_job = self.after(self.FLIP_FRAME_MS, step)

        step()

    def _draw_card_back(self, x1: int, y1: int, x2: int, y2: int, scale: int) -> None:
        """Theme-tinted card back (hidden face)."""
        theme = _theme()
        fill = theme.panel_bg
        accent = theme.panel_border
        _draw_card_frame(self, x1, y1, x2, y2, fill, accent, scale)
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2
        # Inner diamond / pattern
        inset = 4 * scale
        _px_frame(
            self,
            x1 + inset,
            y1 + inset,
            x2 - inset,
            y2 - inset,
            accent,
            max(1, scale),
        )
        mark = max(3 * scale, (x2 - x1) // 5)
        _px_diamond(
            self,
            cx,
            cy,
            mark,
            max(1, scale),
            _shift_hex(fill, 18),
            accent,
        )
        self.create_text(
            cx,
            cy,
            text="CO",
            fill=theme.title_fg,
            font=self._font(0.14, 10),
        )

    def _draw_card_front(self, x1: int, y1: int, x2: int, y2: int, scale: int, *, hover: bool) -> None:
        fill, accent, text_color = self._fill_colors()
        if hover and not self.disabled:
            _draw_bloom(self, x1, y1, x2, y2, accent, scale)
            fill = _shift_hex(fill, 22)
        _draw_card_frame(self, x1, y1, x2, y2, fill, accent, scale)

        cx = (x1 + x2) // 2
        title_y = y1 + 7 * scale
        stats_y = int(self._height * 0.54)
        detail_y = y2 - 6 * scale
        style = _theme().card_style
        div_x1 = x1 + 5 * scale
        div_x2 = x2 - 5 * scale
        if style not in ("shadow", "circuit", "village"):
            divider_y1 = int(self._height * 0.30)
            divider_y2 = int(self._height * 0.76)
            self.create_rectangle(
                div_x1, divider_y1, div_x2, divider_y1 + scale, fill=accent, outline="", width=0
            )
            self.create_rectangle(
                div_x1, divider_y2, div_x2, divider_y2 + scale, fill=accent, outline="", width=0
            )
        elif style == "circuit":
            self.create_rectangle(
                div_x1, y1 + 5 * scale, div_x2, y1 + 5 * scale + max(1, scale // 2),
                fill=accent, outline="", width=0,
            )

        self.create_text(
            cx,
            title_y,
            text=self.card.name.upper(),
            fill=text_color,
            font=self._font(0.10, 8),
            width=max(20, (x2 - x1) - 10 * scale),
            justify="center",
        )
        stats, detail = self.card.face_stats()
        if self.disabled:
            detail = "cooling down"
        elif self.card.is_borrowed:
            detail = "borrowed"

        stats_color = "#ffffff"
        self.create_text(
            cx,
            stats_y,
            text=stats,
            fill=stats_color,
            font=self._font(0.13, 8),
            justify="center",
        )
        self.create_text(
            cx,
            detail_y,
            text=detail,
            fill=text_color,
            font=self._font_regular(0.08, 8),
            width=max(20, (x2 - x1) - 8 * scale),
            justify="center",
        )

        if self.card.lava_marked:
            lava_fill = "#ff8a1a"
            self.create_rectangle(
                x1 + 3 * scale,
                y1 + 3 * scale,
                x1 + 14 * scale,
                y1 + 14 * scale,
                fill=lava_fill,
                outline="#ffd1a6",
                width=max(1, scale),
            )
            self.create_text(
                x1 + 8 * scale,
                y1 + 8 * scale,
                text="LAVA",
                fill="#fff8ee",
                font=self._font_regular(0.055, 7),
                justify="center",
            )

    def _draw(self, hover: bool | None = None) -> None:
        if hover is None:
            hover = self._hover
        self.delete("all")
        scale = _pixel_scale(self._width)
        pad = scale
        # Horizontal squash for flip illusion (1 at faces, 0 at edge-on)
        squash = abs(1.0 - 2.0 * self._flip_t)
        squash = max(0.06, squash)
        full_w = self._width - 2 * pad
        draw_w = max(2, int(full_w * squash))
        cx = self._width // 2
        x1 = cx - draw_w // 2
        x2 = cx + draw_w // 2
        y1, y2 = pad, self._height - pad

        show_front = self._flip_t >= 0.5
        if show_front:
            self._draw_card_front(x1, y1, x2, y2, scale, hover=hover)
        else:
            self._draw_card_back(x1, y1, x2, y2, scale)

    def _on_click(self, _event=None) -> None:
        if not self.disabled and self.command:
            # Ensure face is up when selecting
            if self.flip_on_hover and self._flip_t < 0.5:
                self._flip_t = 1.0
                self._draw()
            self.command()

    def _on_enter(self, _event=None) -> None:
        self._hover = True
        if self.flip_on_hover:
            self._animate_flip_to(0.0)
        else:
            self._draw(hover=True)
        self._show_detail_popup()

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._hide_detail_popup()
        if self.flip_on_hover:
            self._animate_flip_to(1.0)
        else:
            self._draw(hover=False)

    def _on_motion(self, _event=None) -> None:
        if self._hover:
            self._position_detail_popup()

    def _show_detail_popup(self) -> None:
        self._hide_detail_popup()
        popup = tk.Toplevel(self)
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(bg=_theme().panel_border)
        text = tk.Label(
            popup,
            text=f"{self.card.name}\n\n{self.card.effect}",
            justify="left",
            anchor="w",
            wraplength=560,
            padx=20,
            pady=16,
            bg=_theme().panel_bg,
            fg=_theme().body_fg,
            font=(_font_family(), _mc_font_size(20)),
        )
        text.pack(padx=4, pady=4)
        popup.update_idletasks()
        self._detail_popup = popup
        self._position_detail_popup()

    def _position_detail_popup(self) -> None:
        popup = self._detail_popup
        if popup is None:
            return
        try:
            if not popup.winfo_exists():
                self._detail_popup = None
                return
            pointer_x = self.winfo_pointerx()
            pointer_y = self.winfo_pointery()
        except tk.TclError:
            self._detail_popup = None
            return
        x = pointer_x + 16
        y = pointer_y + 16
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        popup_w = popup.winfo_width()
        popup_h = popup.winfo_height()
        if x + popup_w > screen_w:
            x = max(0, pointer_x - popup_w - 16)
        if y + popup_h > screen_h:
            y = max(0, pointer_y - popup_h - 16)
        popup.geometry(f"+{x}+{y}")

    def _hide_detail_popup(self) -> None:
        if self._detail_popup is None:
            return
        try:
            self._detail_popup.destroy()
        except tk.TclError:
            pass
        self._detail_popup = None


class RoundedTargetButton(tk.Canvas):
    """Rounded-square button for choosing a target player."""

    def __init__(
        self,
        parent: tk.Misc,
        player: Player,
        subtitle: str,
        *,
        command,
        is_self: bool = False,
        bot_photo_getter=None,
        team_name: str | None = None,
        width: int = TARGET_MIN,
        height: int | None = None,
    ) -> None:
        height = height or width
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=_theme().target_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.player = player
        self.subtitle = subtitle
        self.command = command
        self.is_self = is_self
        self._bot_photo_getter = bot_photo_getter
        self.team_name = team_name
        self._hover = False
        self._size = width
        self._bot_photo = None
        self._draw()
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    @staticmethod
    def _player_number(player: Player) -> str:
        if player.name.startswith("player-"):
            return player.name.split("-", 1)[1]
        if getattr(player, "is_keis", False):
            return player.name.split(" ", 1)[1]
        letters = "".join(character for character in player.name if character.isalpha())
        return letters[:2].upper() or player.name

    def set_size(self, size: int) -> None:
        size = max(TARGET_MIN, size)
        if size == self._size:
            return
        self._size = size
        self.configure(width=size, height=size)
        self._draw(self._hover)

    def _colors(self, hover: bool) -> tuple[str, str, str]:
        theme = _theme()
        if self.is_self:
            fill, accent, text = theme.target_self
        else:
            fill, accent, text = theme.target_other
        if hover:
            fill = _shift_hex(fill, 22)
        return fill, accent, text

    def _draw_badge(
        self,
        cx: int,
        cy: int,
        accent: str,
        text_color: str,
        *,
        icon_scale: float = 0.42,
    ) -> None:
        if self.player.is_bot and self._bot_photo_getter is not None:
            icon_size = max(32, int(self._size * icon_scale))
            icon_size = (icon_size // 8) * 8
            photo = self._bot_photo_getter(icon_size)
            if photo is not None:
                self._bot_photo = photo
                self.create_image(cx, cy, image=photo)
                return
        number = self._player_number(self.player)
        number_item = self.create_text(
            cx,
            cy,
            text=number,
            fill=accent,
            font=(_font_family(), _mc_font_size(max(10, self._size // 6)), "bold"),
            justify="center",
        )
        if getattr(self.player, "is_keis", False):
            number_bounds = self.bbox(number_item)
            if number_bounds is not None:
                key_size = max(8, int(self._size * 0.12))
                _draw_key_symbol(
                    self,
                    number_bounds[0] - key_size - 4,
                    cy,
                    accent,
                    key_size,
                )

    def _draw(self, hover: bool = False) -> None:
        self.delete("all")
        fill, accent, text_color = self._colors(hover)
        s = self._size
        scale = _pixel_scale(s)
        pad = scale
        if hover:
            _draw_bloom(self, pad, pad, s - pad, s - pad, accent, scale)
        _draw_card_frame(self, pad, pad, s - pad, s - pad, fill, accent, scale)
        cx = s // 2
        if self.team_name is not None:
            self.create_text(
                cx,
                int(s * 0.10),
                text=self.team_name,
                fill=accent,
                font=(_font_family(), _mc_font_size(max(7, s // 15)), "bold"),
                width=s - pad * 6,
                justify="center",
            )
            self.create_text(
                cx,
                int(s * 0.23),
                text=self.player.name,
                fill=text_color,
                font=(_font_family(), _mc_font_size(max(7, s // 15))),
                width=s - pad * 6,
                justify="center",
            )
            self._draw_badge(
                cx, int(s * 0.46), accent, text_color, icon_scale=0.30
            )
            hp_y = int(s * 0.70)
            subtitle_y = int(s * 0.88)
        else:
            self._draw_badge(cx, int(s * 0.34), accent, text_color)
            hp_y = int(s * 0.62)
            subtitle_y = int(s * 0.82)
        target_hp = "∞" if self.player.cheats_enabled else f"{self.player.hp}/{self.player.max_hp}"
        self.create_text(
            cx,
            hp_y,
            text=target_hp,
            fill=accent,
            font=(_font_family(), _mc_font_size(max(8, s // 9)), "bold"),
            justify="center",
        )
        self.create_text(
            cx,
            subtitle_y,
            text=self.subtitle,
            fill=text_color,
            font=(_font_family(), _mc_font_size(max(8, s // 14))),
            width=s - pad * 6,
            justify="center",
        )

    def _on_click(self, _event=None) -> None:
        if self.command:
            self.command()

    def _on_enter(self, _event=None) -> None:
        self._hover = True
        self._draw(hover=True)

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._draw(hover=False)


HUD_CHIP_W = 220
HUD_CHIP_H = 112
ART_BTN_W = 200
ART_BTN_H = 52


def _hud_chip_size(
    player: Player, *, show_team_name: bool = False
) -> tuple[int, int]:
    """Scale top HUD chips so larger HP pools get roomier chips."""
    ref = max(int(getattr(player, "max_hp", 1) or 1), 1)
    # log curve: ~100 HP ≈ base, 500 ≈ +18%, 1000 ≈ +30%, 5000 ≈ +50%
    factor = 0.78 + 0.20 * math.log10(ref + 20)
    factor = max(0.82, min(1.70, factor))
    hp_text = (
        "∞ HP"
        if player.alive and player.cheats_enabled
        else f"{player.hp}/{player.max_hp} HP"
        if player.alive
        else "OUT"
    )
    char_w = max(8, int(round(9.5 * factor)))
    width = max(int(round(HUD_CHIP_W * factor)), len(hp_text) * char_w + 28)
    height = max(int(round(HUD_CHIP_H * factor)), int(round(64 * factor)))
    if getattr(player, "character", None):
        height = max(height, int(round(90 * factor)))
    jelly_beans = getattr(player, "jelly_beans", None)
    if jelly_beans is not None:
        width = max(
            width,
            len(f"JELLY BEANS: {jelly_beans}") * char_w + 28,
        )
    statuses = _player_statuses(player)
    if statuses:
        height = max(height, int(round(80 * factor)))
        status_widths = [_status_item_width(player, status) for status in statuses]
        status_width = sum(status_widths) + max(0, len(status_widths) - 1) * 4 + 16
        width = max(width, status_width)
    if show_team_name:
        height += int(round(24 * factor))
    # Keep pixel-ish even sizes
    return width - (width % 2), height - (height % 2)


def _player_statuses(player: Player) -> tuple[str, ...]:
    if not player.alive:
        return ()
    statuses: list[str] = []
    if player.stun_turns > 0:
        statuses.append("stunned")
    if player.freeze_skip_turns > 0:
        statuses.append("frozen")
    if player.smoke_turns > 0:
        statuses.append("smoke")
    if player.shield_charges > 0:
        statuses.append("shield")
    if any(card.lava_marked for card in player.hand):
        statuses.append("lava")
    if player.poisoned:
        statuses.append("poison")
    if any(mark.turns_left > 0 for mark in player.reaper_marks):
        statuses.append("reaper")
    if any(mark.turns_left > 0 for mark in player.vampire_marks):
        statuses.append("vampire")
    return tuple(statuses)


def _status_badge_count(player: Player, status: str) -> int:
    if status == "stunned":
        return player.stun_turns
    if status == "smoke":
        return player.smoke_turns
    if status == "shield":
        return player.shield_charges
    if status == "lava":
        return sum(card.lava_marked for card in player.hand)
    if status == "poison":
        return sum(poison.turns_left > 0 for poison in player.poisons)
    if status == "reaper":
        return min(
            mark.turns_left for mark in player.reaper_marks if mark.turns_left > 0
        )
    if status == "vampire":
        return sum(mark.turns_left > 0 for mark in player.vampire_marks)
    raise ValueError(f"Unknown status badge: {status}")


class PixelCloseButton(tk.Canvas):
    """Small pixel-art X button for closing overlays."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        command=None,
        size: int = LOG_CLOSE_SIZE,
        bg: str | None = None,
    ) -> None:
        super().__init__(
            parent,
            width=size,
            height=size,
            bg=bg if bg is not None else _theme().log_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.command = command
        self._hover = False
        self._size = size
        self._draw()
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _draw(self, hover: bool = False) -> None:
        self.delete("all")
        art = _theme().cards
        fill, accent, _text = art.heavy_hit
        if hover:
            fill = _shift_hex(fill, 28)
            accent = _shift_hex(accent, 20)
        s = max(2, self._size // 14)
        pad = s
        _draw_card_frame(self, pad, pad, self._size - pad, self._size - pad, fill, accent, s)
        # Pixel X made of thick diagonal bars
        m = self._size // 2
        arm = self._size // 2 - 3 * s
        thickness = max(s, ((s + 1) // s) * s)
        for dx in range(-(thickness // s), thickness // s + 1):
            ox = dx * s
            _px_line(self, m - arm + ox, m - arm, m + arm + ox, m + arm, s, accent)
            _px_line(self, m + arm + ox, m - arm, m - arm + ox, m + arm, s, accent)

    def _on_click(self, _event=None) -> None:
        if self.command:
            self.command()

    def _on_enter(self, _event=None) -> None:
        self._hover = True
        self._draw(hover=True)

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._draw(hover=False)


class ThemedArtButton(tk.Canvas):
    """Action button drawn with the active theme's card-frame art."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        *,
        command=None,
        width: int = ART_BTN_W,
        height: int = ART_BTN_H,
        palette: str = "normal",
        bg: str | None = None,
        text_scale: float = 1.0,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=bg if bg is not None else _theme().screen_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._label = text
        self.command = command
        self._palette = palette
        self._disabled = False
        self._hover = False
        self._width = width
        self._height = height
        self._text_scale = text_scale
        self._draw()
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _colors(self, hover: bool) -> tuple[str, str, str]:
        art = _theme().cards
        mapping = {
            "normal": art.normal,
            "heal": art.heal,
            "heavy_hit": art.heavy_hit,
            "steal": art.steal,
            "poison": art.poison,
            "selected": art.selected,
            "disabled": art.disabled,
        }
        fill, accent, text = mapping.get(
            "disabled" if self._disabled else self._palette,
            art.normal,
        )
        if hover and not self._disabled:
            fill = _shift_hex(fill, 22)
        return fill, accent, text

    def state(self, states: list[str] | tuple[str, ...]) -> None:
        if "disabled" in states:
            self._disabled = True
        if "!disabled" in states:
            self._disabled = False
        self.configure(cursor="arrow" if self._disabled else "hand2")
        self._draw()

    def set_text(self, text: str) -> None:
        self._label = text
        self._draw(hover=self._hover)

    def _draw(self, hover: bool = False) -> None:
        self.delete("all")
        fill, accent, text_color = self._colors(hover)
        scale = _pixel_scale(min(self._width, self._height * 2))
        pad = scale
        x1, y1 = pad, pad
        x2, y2 = self._width - pad, self._height - pad
        _draw_pixel_panel(self, x1, y1, x2, y2, fill, accent, scale)
        self.create_text(
            self._width // 2,
            self._height // 2,
            text=self._label.upper(),
            fill=text_color,
            font=(
                _font_family(),
                _mc_font_size(max(10, int(self._height // 3 * self._text_scale))),
                "bold",
            ),
            justify="center",
        )

    def _on_click(self, _event=None) -> None:
        if not self._disabled and self.command:
            self.command()

    def _on_enter(self, _event=None) -> None:
        self._hover = True
        self._draw(hover=True)

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._draw(hover=False)


class UniquePickCard(tk.Canvas):
    """Big card-framed toggle for Steal / Heavy Hit / Shield (label only)."""

    def __init__(
        self,
        parent: tk.Misc,
        label: str,
        *,
        variable: tk.BooleanVar,
        command=None,
        palette: str = "normal",
        bg: str | None = None,
        width: int = UNIQUE_PICK_W,
        height: int = UNIQUE_PICK_H,
        locked: bool = False,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=bg if bg is not None else _theme().screen_bg,
            highlightthickness=0,
            bd=0,
            cursor="arrow" if locked else "hand2",
        )
        self._label = label
        self.variable = variable
        self.command = command
        self._palette = palette
        self._locked = locked
        self._hover = False
        self._width = width
        self._height = height
        self._draw()
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        if not locked:
            try:
                self.variable.trace_add("write", lambda *_: self._draw(self._hover))
            except tk.TclError:
                pass

    def _colors(self, hover: bool) -> tuple[str, str, str]:
        art = _theme().cards
        selected = bool(self.variable.get())
        if self._locked:
            fill, accent, text = art.disabled
        elif selected:
            fill, accent, text = art.selected
        else:
            mapping = {
                "normal": art.normal,
                "heal": art.heal,
                "heavy_hit": art.heavy_hit,
                "steal": art.steal,
                "poison": art.poison,
                "selected": art.selected,
                "disabled": art.disabled,
            }
            fill, accent, text = mapping.get(self._palette, art.normal)
        if hover and not selected and not self._locked:
            fill = _shift_hex(fill, 22)
        return fill, accent, text

    def _draw(self, hover: bool = False) -> None:
        self.delete("all")
        fill, accent, text_color = self._colors(hover)
        scale = _pixel_scale(min(self._width, self._height))
        pad = scale
        x1, y1 = pad, pad
        x2, y2 = self._width - pad, self._height - pad
        _draw_card_frame(self, x1, y1, x2, y2, fill, accent, scale)
        selected = bool(self.variable.get())
        title_size = _mc_font_size(max(12, self._height // 7))
        self.create_text(
            self._width // 2,
            self._height // 2 - (12 if selected or self._locked else 0),
            text=self._label.upper(),
            fill=text_color,
            font=(_font_family(), title_size, "bold"),
            justify="center",
            width=self._width - 4 * scale,
        )
        footer = None
        if self._locked:
            footer = "USED"
        elif selected:
            footer = "EQUIPPED"
        if footer:
            mark_size = _mc_font_size(max(9, self._height // 10))
            self.create_text(
                self._width // 2,
                self._height - 5 * scale,
                text=footer,
                fill=accent,
                font=(_font_family(), mark_size, "bold"),
                justify="center",
            )

    def _on_click(self, _event=None) -> None:
        if self._locked:
            return
        self.variable.set(not bool(self.variable.get()))
        if self.command:
            self.command()
        self._draw(self._hover)

    def _on_enter(self, _event=None) -> None:
        if self._locked:
            return
        self._hover = True
        self._draw(hover=True)

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._draw(hover=False)


def _draw_key_symbol(
    canvas: tk.Canvas, center_x: int, center_y: int, color: str, size: int
) -> None:
    radius = max(3, size // 3)
    line_width = max(2, size // 5)
    shaft_end = center_x + size
    canvas.create_oval(
        center_x - radius,
        center_y - radius,
        center_x + radius,
        center_y + radius,
        outline=color,
        width=line_width,
    )
    canvas.create_line(
        center_x + radius - 1,
        center_y,
        shaft_end,
        center_y,
        fill=color,
        width=line_width,
    )
    tooth_x = center_x + size // 2
    canvas.create_line(
        tooth_x,
        center_y,
        tooth_x,
        center_y + radius,
        fill=color,
        width=line_width,
    )
    canvas.create_line(
        shaft_end,
        center_y,
        shaft_end,
        center_y + radius,
        fill=color,
        width=line_width,
    )


class PixelHudChip(tk.Canvas):
    """Pixel-art HP chip; the active player's panel is the turn indicator."""

    def __init__(
        self,
        parent: tk.Misc,
        player: Player,
        *,
        is_active: bool,
        team_name: str | None = None,
        status_icon_getter: Callable[[str], tk.PhotoImage],
    ) -> None:
        w, h = _hud_chip_size(player, show_team_name=team_name is not None)
        super().__init__(
            parent,
            width=w,
            height=h,
            bg=_theme().screen_bg,
            highlightthickness=0,
            bd=0,
        )
        self.team_name = team_name
        self.player = player
        self.is_active = is_active
        self._status_icon_getter = status_icon_getter
        self._status_photos: list[tk.PhotoImage] = []
        self._width = w
        self._height = h
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w, h = _hud_chip_size(
            self.player, show_team_name=self.team_name is not None
        )
        if w != self._width or h != self._height:
            self._width, self._height = w, h
            self.configure(width=w, height=h)
        theme = _theme()
        if not self.player.alive:
            fill, accent, text_color = theme.hud_dead
        elif self.is_active:
            fill, accent, text_color = theme.hud_active
        else:
            fill, accent, text_color = theme.hud_idle
        scale = max(2, min(w, h) // 24)
        _draw_pixel_panel(self, 0, 0, w, h, fill, accent, scale)
        cx = w // 2
        name = self.player.name.upper()
        name_size = _mc_font_size(max(14, h // 7))
        hp_size = _mc_font_size(max(10, h // 7))
        status_size = _mc_font_size(max(9, h // 10))
        character = getattr(self.player, "character", None)
        jelly_beans = getattr(self.player, "jelly_beans", None)
        if character is not None:
            name_y = int(h * 0.23)
            character_y = int(h * 0.43)
            hp_y = int(h * 0.63)
            status_y = int(h * 0.84)
        elif jelly_beans is not None:
            name_y = int(h * 0.22)
            hp_y = int(h * 0.43)
            character_y = int(h * 0.63)
            status_y = int(h * 0.83)
        else:
            name_y = int(h * (0.36 if self.team_name is not None else 0.28))
            hp_y = int(h * 0.58)
            status_y = int(h * 0.78)
        if self.team_name is not None:
            self.create_text(
                cx,
                int(h * 0.17),
                text=self.team_name.upper(),
                fill=accent,
                font=(_font_family(), status_size, "bold"),
                width=w - 24,
                justify="center",
            )
        name_item = self.create_text(
            cx,
            name_y,
            text=name,
            fill=accent if self.is_active else text_color,
            font=(_font_family(), name_size, "bold" if self.is_active else "normal"),
            justify="center",
        )
        if getattr(self.player, "is_keis", False):
            name_bounds = self.bbox(name_item)
            if name_bounds is not None:
                key_size = max(10, scale * 3)
                _draw_key_symbol(
                    self,
                    name_bounds[0] - key_size - 6,
                    name_y,
                    accent,
                    key_size,
                )
        if character is not None:
            character_label = {
                CASEOH_CHARACTER: "ROGUE: 2X DAMAGE",
                OALGO_CHARACTER: "TANK: HALF DAMAGE",
                SPEED_CHARACTER: "ASSASSIN: 2X HP",
                KREEKCRAFT_CHARACTER: "MAGE: +2 UNIQUE",
            }.get(character, character.upper())
            self.create_text(
                cx,
                character_y,
                text=character_label,
                fill=text_color,
                font=(_font_family(), status_size, "bold"),
                justify="center",
            )
        hp_text = (
            "∞ HP"
            if self.player.alive and self.player.cheats_enabled
            else f"{self.player.hp}/{self.player.max_hp} HP"
            if self.player.alive
            else "OUT"
        )
        self.create_text(
            cx,
            hp_y,
            text=hp_text,
            fill=accent if self.player.alive else text_color,
            font=(_font_family(), hp_size, "bold"),
            justify="center",
        )
        if jelly_beans is not None:
            self.create_text(
                cx,
                character_y,
                text=f"JELLY BEANS: {jelly_beans}",
                fill=text_color,
                font=(_font_family(), status_size, "bold"),
                justify="center",
            )
        statuses = _player_statuses(self.player)
        if statuses:
            status_widths = [
                _status_item_width(self.player, status) for status in statuses
            ]
            gap = 4
            total_width = sum(status_widths) + max(0, len(statuses) - 1) * gap
            x = cx - total_width // 2
            self._status_photos = []
            for status, item_width in zip(statuses, status_widths):
                if status == "frozen":
                    self.create_text(
                        x + item_width // 2,
                        status_y,
                        text=f"FROZEN ({self.player.freeze_skip_turns})",
                        fill=accent,
                        font=(
                            _font_family(),
                            _mc_font_size(max(7, status_size - 1)),
                            "bold",
                        ),
                        justify="center",
                    )
                else:
                    photo = self._status_icon_getter(status)
                    self._status_photos.append(photo)
                    self.create_image(
                        x + STATUS_ICON_SIZE // 2,
                        status_y,
                        image=photo,
                    )
                    badge_text = str(_status_badge_count(self.player, status))
                    badge_width = max(13, len(badge_text) * 6 + 4)
                    badge_right = x + STATUS_ICON_SIZE + 3
                    badge_top = status_y - STATUS_ICON_SIZE // 2 - 4
                    badge_bottom = badge_top + 14
                    self.create_oval(
                        badge_right - badge_width,
                        badge_top,
                        badge_right,
                        badge_bottom,
                        fill=text_color,
                        outline=accent,
                    )
                    self.create_text(
                        badge_right - badge_width // 2,
                        (badge_top + badge_bottom) // 2,
                        text=badge_text,
                        fill=fill,
                        font=(
                            _font_family(),
                            _mc_font_size(max(7, status_size - 2)),
                            "bold",
                        ),
                        justify="center",
                    )
                x += item_width + gap

class CrashOutApp(tk.Tk):
    def __init__(self) -> None:
        restore_theme_preference()
        super().__init__()
        self.title("Crash Out")
        self.geometry("920x700")
        self.minsize(480, 400)
        self._screen = "main_menu"
        self._play_banner = ""
        self._game_over_winner: str | None = None
        self._death_causes: dict[int, str] = {}
        self._leaderboard_store = LeaderboardStore()
        self._survival_store = SurvivalDraftStore(CONFIG_DIR / "survival_draft.sqlite3")
        self._leaderboard_metric = "wins"
        self._match_kills: list[int] = []
        self._match_damage: list[int] = []
        self._leaderboard_pending = False
        self._fullscreen = False
        self._lan_servers: list[subprocess.Popen] = []
        self.bind("<F11>", self._toggle_fullscreen)

        self.settings: MatchSettings | None = None
        self.players: list[Player] = []
        self._cheat_saved_hands: dict[int, list[Card]] = {}
        self.game_mode = "Standard"
        self.team_mode = False
        self.standard_mode_var: tk.StringVar
        self.crafted: list[Card] = []
        self.all_player_decks: list[list[Card]] = []
        self._randomized_bot_deck: list[Card] | None = None
        self.player_names: list[str] = []
        self.team_assignments: list[str] = []
        self.team_display_names: dict[str, str] = {}
        self._team_last_active: dict[str, int] = {}
        self._survival_balances: dict[str, int] = {}
        self._survival_offer_card: Card | None = None
        self._survival_high_bid = 0
        self._survival_high_bidder: int | None = None
        self._survival_bid_candidates: set[int] = set()
        self._survival_passed: set[int] = set()
        self._survival_last_bidder = -1
        self._survival_current_bidder: int | None = None
        self._survival_cards_to_buy = 0
        self._survival_kill_awarded: set[int] = set()
        self._survival_match_awarded = False
        self._survival_trade_offer: tuple[int, int, int, int] | None = None
        self.crafting_player = 1
        self.craft_slot = 1
        self.active = 0
        self.pending_card: Card | None = None
        self.pending_target_idx: int | None = None
        self.starting_hp = DEFAULT_STARTING_HP
        self._busy = False
        self._borrows: list[ActiveBorrow] = []
        self._game_log: list[str] = []
        self._log_cheat_buffer: list[str] = []
        self.log: tk.Text | None = None
        self.show_deck_inspector = False
        self.enable_game_log = True
        self._log_view = "log"
        self._log_title_label: tk.Label | None = None
        self._log_inspector_button: ThemedArtButton | None = None
        self._card_faces: list[RoundedCardButton] = []
        self._hand_outer: tk.Frame | None = None
        self._overlay_host = tk.Frame(self, bg=_theme().screen_bg)
        self._target_overlay: tk.Canvas | None = None
        self._log_overlay: tk.Canvas | None = None
        self._log_panel: tk.Misc | None = None
        self._log_inner_id: int | None = None
        self._craft_scale: ttk.Scale | None = None
        self._target_row: tk.Frame | None = None
        self._target_buttons: list[RoundedTargetButton] = []
        self._target_canvas: tk.Canvas | None = None
        self._target_window: int | None = None
        self._bot_photo_cache: dict[int, tk.PhotoImage] = {}
        self._status_icon_cache: dict[str, tk.PhotoImage] = {}
        self.preview: RoundedCardButton | None = None
        self.preview_status: ttk.Label | None = None
        self._theme_label: tk.Canvas | None = None
        self._setup_rules_label: tk.Canvas | None = None
        self._music_volume_label: tk.Label | None = None
        self._main_menu_volume_var: tk.DoubleVar | None = None
        self._match_started_at: float | None = None
        self._match_timer_label: tk.Label | None = None
        self._match_timer_job: str | None = None
        self._zombie_human_count = 0
        self._zombie_indices: set[int] = set()
        self._zombies_spawned = 0
        self._zombie_wave = 0
        self._zombie_wave_waiting = False
        self._zombie_round_acted: set[int] = set()
        self._bot_turn_job: str | None = None
        self._hud_chips: list[PixelHudChip] = []
        self._hud_bar: tk.Frame | None = None
        self._bg_photo: tk.PhotoImage | None = None
        self._bg_tint: str | None = None
        self._widget_bg_photos: dict[int, tk.PhotoImage] = {}
        self._ui_fill = False
        self._ui_front_wallpaper = False
        self._last_container_size = (0, 0)
        self._bg_resize_job: str | None = None
        self.bind("<Escape>", self._on_escape_overlay)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass
        self._apply_theme_styles()

        # Single wallpaper layer lives on the container canvas. Root uses a solid
        # tint so the outer pad doesn't stack a second patterned background.
        self.container = tk.Canvas(self, highlightthickness=0, bd=0, bg=_theme().screen_bg)
        self.container.pack(fill="both", expand=True, padx=16, pady=16)
        self._ui = tk.Frame(self.container, bg=_theme().screen_bg)
        self._ui_win = self.container.create_window(0, 0, anchor="nw", window=self._ui)
        self.container.bind("<Configure>", self._on_container_configure)
        self._refresh_wallpapers()
        self.show_main_menu()

    def _apply_theme_styles(self) -> None:
        theme = _theme()
        self.configure(bg=theme.screen_bg)
        if hasattr(self, "container"):
            self.container.configure(bg=theme.screen_bg)
        if hasattr(self, "_ui"):
            self._ui.configure(bg=theme.screen_bg)
        if hasattr(self, "_overlay_host"):
            self._overlay_host.configure(bg=theme.screen_bg)
        if hasattr(self, "container"):
            self._refresh_wallpapers()
        self.style.configure(
            "Title.TLabel",
            font=(_font_family(), 22, "bold"),
            foreground=theme.title_fg,
            background=theme.screen_bg,
        )
        self.style.configure(
            "Body.TLabel",
            font=(_font_family(), 11),
            foreground=theme.body_fg,
            background=theme.screen_bg,
        )
        self.style.configure(
            "Log.TLabel",
            font=(_font_family(), 10),
            foreground=theme.log_fg,
            background=theme.log_bg,
        )
        self.style.configure("Accent.TButton", font=(_font_family(), 11, "bold"))
        self.style.configure(
            "SetupTitle.TLabel",
            font=(_font_family(), 32, "bold"),
            foreground=theme.title_fg,
            background=theme.screen_bg,
        )
        self.style.configure(
            "SetupBody.TLabel",
            font=(_font_family(), 16),
            foreground=theme.body_fg,
            background=theme.screen_bg,
        )
        self.style.configure(
            "Setup.TButton",
            font=(_font_family(), 16, "bold"),
            padding=(16, 8),
        )
        self.style.configure(
            "Setup.TCombobox",
            font=(_font_family(), 16),
        )
        self.style.configure(
            "Setup.TEntry",
            font=(_font_family(), 16),
        )
        self.style.configure(
            "Lab.TCheckbutton",
            font=(_font_family(), 16),
            background=theme.screen_bg,
            foreground=theme.body_fg,
        )
        self.style.configure(
            "Green.Horizontal.TScale",
            troughcolor=theme.scale_trough,
            background=theme.scale_fill,
            bordercolor=theme.scale_border,
            lightcolor=theme.scale_light,
            darkcolor=theme.scale_dark,
        )
        self.style.map(
            "Green.Horizontal.TScale",
            background=[("active", theme.scale_light), ("!disabled", theme.scale_fill)],
        )

    def _refresh_current_screen(self) -> None:
        if self._screen == "main_menu":
            self.show_main_menu()
        elif self._screen == "updates":
            self.show_updates()
        elif self._screen == "setup":
            self.show_setup()
        elif self._screen == "craft":
            self.show_craft()
        elif self._screen == "deck_complete":
            self._show_crafted_deck_complete()
        elif self._screen == "play":
            self.show_play(self._play_banner)
        elif self._screen == "game_over":
            self.show_game_over(self._game_over_winner)
        elif self._screen == "leaderboards":
            self.show_leaderboards(self._leaderboard_metric)

    def _on_random_theme(self) -> None:
        theme = randomize_theme()
        self._apply_theme_styles()
        self._refresh_current_screen()
        self._sync_theme_picker(theme)
        play_sfx(SFX_THEME_CHANGE)

    def _on_reset_theme(self) -> None:
        theme = reset_theme()
        self._apply_theme_styles()
        self._refresh_current_screen()
        self._sync_theme_picker(theme)
        play_sfx(SFX_THEME_CHANGE)

    def _sync_theme_picker(self, theme) -> None:
        if self._theme_label is not None and self._theme_label.winfo_exists():
            self._set_menu_text(
                self._theme_label,
                f"Theme: {theme.name} ({theme.card_style}) — {theme.font_family}",
            )
        if getattr(self, "theme_var", None) is not None:
            try:
                self.theme_var.set(theme.name)
            except tk.TclError:
                pass

    def _on_pick_theme(self, _event: tk.Event | None = None) -> None:
        name = self.theme_var.get().strip() if getattr(self, "theme_var", None) else ""
        if not name:
            return
        theme = apply_theme_by_name(name)
        if theme is None:
            return
        self._apply_theme_styles()
        self._refresh_current_screen()
        self._sync_theme_picker(theme)
        play_sfx(SFX_THEME_CHANGE)

    def _reset_game(self) -> None:
        """Clear match progress and return to setup; keep the active theme."""
        if not messagebox.askyesno(
            "Reset Game",
            "Are you sure you want to reset the game? All current match progress will be lost.",
            parent=self,
        ):
            return
        play_sfx(SFX_UI_CLICK)
        self._busy = False
        self.settings = None
        self.players = []
        self._cheat_saved_hands.clear()
        self.game_mode = "Standard"
        self.team_mode = False
        self.crafted = []
        self.all_player_decks = []
        self._randomized_bot_deck = None
        self._randomized_bot_deck = None
        self.player_names = []
        self.team_assignments = []
        self.team_display_names = {}
        self.crafting_player = 1
        self.craft_slot = 1
        self.active = 0
        self.pending_card = None
        self.pending_target_idx = None
        self.starting_hp = DEFAULT_STARTING_HP
        self._borrows = []
        self._game_log = []
        self._death_causes = {}
        self._death_causes = {}
        self._match_kills = []
        self._match_damage = []
        self._leaderboard_pending = False
        self._play_banner = ""
        self._game_over_winner = None
        self._match_started_at = None
        self._zombie_human_count = 0
        self._zombie_indices = set()
        self._zombies_spawned = 0
        self._zombie_wave = 0
        self._zombie_wave_waiting = False
        self._zombie_round_acted = set()
        self._stop_match_timer()
        stop_bgm()
        self.show_main_menu()

    def _on_close(self) -> None:
        for server in self._lan_servers:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
        self._lan_servers.clear()
        save_theme_preference()
        shutdown_audio()
        self.destroy()

    def _on_bgm_volume(self, value: str) -> None:
        try:
            set_bgm_volume(float(value) / 100.0)
        except ValueError:
            pass
        if self._music_volume_label is not None and self._music_volume_label.winfo_exists():
            self._music_volume_label.configure(
                text=f"Music  {int(round(get_bgm_volume() * 100))}%"
            )

    def _toggle_fullscreen(self, _event: tk.Event | None = None) -> str:
        self._fullscreen = not self._fullscreen
        self.attributes("-fullscreen", self._fullscreen)
        return "break"

    def _raise_overlay_layer(self) -> None:
        self._overlay_host.place(relx=0, rely=0, relwidth=1, relheight=1)
        try:
            self.container.lower(self._overlay_host)
        except tk.TclError:
            pass
        tk.Misc.tkraise(self._overlay_host)

    def _set_screen_bg(self, color: str) -> None:
        tint_changed = color != self._bg_tint
        self._bg_tint = color
        self.configure(bg=color)
        if hasattr(self, "container"):
            self.container.configure(bg=color)
        if hasattr(self, "_ui"):
            self._ui.configure(bg=color)
        if hasattr(self, "_overlay_host"):
            self._overlay_host.configure(bg=color)
        # Avoid regenerating the container wallpaper on every clear()/turn.
        if tint_changed:
            self._refresh_wallpapers(tint=color)

    def _on_container_configure(self, event: tk.Event) -> None:
        if event.widget is not self.container:
            return
        if event.width < 40 or event.height < 40:
            return
        size = (event.width, event.height)
        if size == self._last_container_size:
            self._layout_ui_window(event.width, event.height)
            return
        self._last_container_size = size
        if self._bg_resize_job is not None:
            try:
                self.after_cancel(self._bg_resize_job)
            except tk.TclError:
                pass
        self._bg_resize_job = self.after(
            40, lambda w=event.width, h=event.height: self._finish_container_resize(w, h)
        )

    def _finish_container_resize(self, width: int, height: int) -> None:
        self._bg_resize_job = None
        self._refresh_container_wallpaper(width, height)
        self._layout_ui_window(width, height)

    def _refresh_wallpapers(self, tint: str | None = None) -> None:
        if tint is not None:
            self._bg_tint = tint
        self.update_idletasks()
        if hasattr(self, "container"):
            cw = max(self.container.winfo_width(), 200)
            ch = max(self.container.winfo_height(), 200)
            self._refresh_container_wallpaper(cw, ch)
            self._layout_ui_window(cw, ch)

    def _refresh_container_wallpaper(self, width: int, height: int) -> None:
        theme = _theme()
        tint = self._bg_tint or theme.screen_bg
        size = (max(1, width), max(1, height))
        if (
            size == getattr(self, "_last_wallpaper_size", None)
            and tint == getattr(self, "_last_wallpaper_tint", None)
            and self._bg_photo is not None
        ):
            self.container.configure(bg=tint)
            self.container.tag_lower("wallpaper")
            return
        photo = generate_theme_wallpaper(theme, size[0], size[1], tint=tint)
        self._bg_photo = photo
        self._last_wallpaper_size = size
        self._last_wallpaper_tint = tint
        self.container.delete("wallpaper")
        self.container.create_image(
            0, 0, anchor="nw", image=photo, tags="wallpaper"
        )
        self.container.tag_lower("wallpaper")
        self.container.configure(bg=tint)

    def _layout_ui_window(self, width: int, height: int) -> None:
        if not hasattr(self, "_ui_win"):
            return
        if self._ui_fill:
            pad = 0 if self._ui_front_wallpaper else 22
            self.container.coords(self._ui_win, pad, pad)
            self.container.itemconfigure(
                self._ui_win,
                anchor="nw",
                width=max(40, width - 2 * pad),
                height=max(40, height - 2 * pad),
            )
        else:
            self._ui.update_idletasks()
            rw = max(self._ui.winfo_reqwidth(), 80)
            rh = max(self._ui.winfo_reqheight(), 80)
            self.container.coords(self._ui_win, width // 2, height // 2)
            self.container.itemconfigure(
                self._ui_win,
                anchor="center",
                width=rw,
                height=rh,
            )
        self.container.itemconfigure(
            "wallpaper",
            state="hidden" if self._ui_front_wallpaper else "normal",
        )
        self.container.tag_raise(self._ui_win)

    def _stop_match_timer(self) -> None:
        if self._match_timer_job is not None:
            try:
                self.after_cancel(self._match_timer_job)
            except tk.TclError:
                pass
            self._match_timer_job = None
        self._match_timer_label = None

    def _cancel_bot_turn(self) -> None:
        if self._bot_turn_job is not None:
            try:
                self.after_cancel(self._bot_turn_job)
            except tk.TclError:
                pass
            self._bot_turn_job = None

    def _update_match_timer(self) -> None:
        if self._match_started_at is None:
            return
        if self._match_timer_label is None or not self._match_timer_label.winfo_exists():
            self._match_timer_job = None
            return
        elapsed = max(0.0, time.monotonic() - self._match_started_at)
        self._match_timer_label.configure(text=f"Time: {format_elapsed_time(elapsed)}")
        self._match_timer_job = self.after(250, self._update_match_timer)

    def _spawn_zombie(self) -> None:
        health = ZOMBIE_BASE_HEALTH + (
            self._zombie_wave - 1
        ) * ZOMBIE_HEALTH_PER_WAVE
        self._zombies_spawned += 1
        zombie = Player(
            name=f"Zombie {self._zombies_spawned}",
            hp=health,
            max_hp=health,
            is_keis=True,
        )
        zombie_idx = len(self.players)
        self.players.append(zombie)
        self._zombie_indices.add(zombie_idx)
        self.append_log(
            f"{zombie.name} joins floor {self._zombie_wave} with {health} HP."
        )

        hud_bar = self._hud_bar
        if hud_bar is not None and hud_bar.winfo_exists():
            chip = PixelHudChip(
                hud_bar,
                zombie,
                is_active=False,
                status_icon_getter=self._get_status_icon,
            )
            chip.pack(side="left", padx=6)
            self._hud_chips.append(chip)

    def _assign_jupiter_characters(self) -> None:
        roles: list[str] = []
        while len(roles) < self._zombie_human_count:
            roles.extend(
                random.sample(JUPITER_CHARACTERS, len(JUPITER_CHARACTERS))
            )

        for player, character in zip(
            self.players[: self._zombie_human_count], roles
        ):
            player.character = character
            self.append_log(f"{player.name} is {character}.")
            if character == SPEED_CHARACTER:
                player.hp *= 2
                player.max_hp *= 2
                self.append_log(f"{player.name} gets 2x HP.")
            elif character == KREEKCRAFT_CHARACTER:
                self._add_kreekcraft_bonus_cards(player)
            elif character == CASEOH_CHARACTER:
                self.append_log(f"{player.name} gets 2x damage.")
            elif character == OALGO_CHARACTER:
                self.append_log(f"{player.name} takes half damage.")

    def _add_kreekcraft_bonus_cards(self, player: Player) -> None:
        assert self.settings is not None
        existing_specials = {
            field
            for field in UNIQUE_CARD_FIELDS
            if any(getattr(card, field) for card in player.hand)
        }
        bonus_cards = self._make_random_crafted_deck(
            self.settings.power_points,
            vs_bot=self.settings.vs_bot,
            deck_size=3,
            excluded_specials=existing_specials,
        )
        if len(bonus_cards) != 2:
            raise RuntimeError("Mage bonus generation must create two cards.")
        next_card_id = max((card.id for card in player.hand), default=0) + 1
        for offset, card in enumerate(bonus_cards):
            card.id = next_card_id + offset
            player.hand.append(card)
        self.append_log(f"{player.name} gets 2 extra unique cards.")

    def _apply_jupiter_wave_bonus(self) -> None:
        for player in self.players[: self._zombie_human_count]:
            if not player.alive:
                continue
            player.max_hp += 50
            self.append_log(f"{player.name}'s max HP increases by 50.")
            for line in apply_heal(player, 100):
                self.append_log("  " + line)

    def _show_jupiter_role_reveal(self) -> None:
        self._screen = "jupiter_roles"
        self.clear()
        theme = _theme()
        center = self._open_menu_panel(theme.screen_bg)
        self._menu_text(
            center,
            "ZOMBIE TOWER",
            theme.screen_bg,
            fg=theme.title_fg,
            size=30,
            bold=True,
        )
        self._menu_text(
            center,
            "Crew assignments — review everyone's role and ability before launch.",
            theme.screen_bg,
            fg=theme.body_fg,
            size=15,
            wraplength=680,
            pady=(8, 14),
        )

        list_frame = tk.Frame(center, bg=theme.panel_bg)
        list_frame.pack(fill="both", expand=True, padx=8)
        roster_canvas = tk.Canvas(
            list_frame,
            width=700,
            height=330,
            bg=theme.panel_bg,
            highlightthickness=0,
            bd=0,
        )
        scrollbar = ttk.Scrollbar(
            list_frame, orient="vertical", command=roster_canvas.yview
        )
        roster_canvas.configure(yscrollcommand=scrollbar.set)
        roster_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        roster = tk.Frame(roster_canvas, bg=theme.panel_bg)
        roster_window = roster_canvas.create_window(
            (0, 0), window=roster, anchor="nw"
        )

        def resize_roster(_event: tk.Event) -> None:
            roster_canvas.configure(scrollregion=roster_canvas.bbox("all"))

        def resize_roster_width(event: tk.Event) -> None:
            roster_canvas.itemconfigure(roster_window, width=event.width)

        roster.bind("<Configure>", resize_roster)
        roster_canvas.bind("<Configure>", resize_roster_width)
        for player in self.players[: self._zombie_human_count]:
            role = player.character or "Unassigned"
            row = tk.Frame(
                roster,
                bg=theme.panel_bg,
                highlightbackground=theme.panel_border,
                highlightthickness=1,
                padx=10,
                pady=8,
            )
            row.pack(fill="x", padx=4, pady=3)
            tk.Label(
                row,
                text=player.name,
                width=18,
                anchor="w",
                bg=theme.panel_bg,
                fg=theme.body_fg,
                font=(_font_family(), 13, "bold"),
            ).pack(side="left", padx=(0, 8))
            tk.Label(
                row,
                text=role.upper(),
                width=14,
                anchor="w",
                bg=theme.panel_bg,
                fg=theme.title_fg,
                font=(_font_family(), 12, "bold"),
            ).pack(side="left", padx=(0, 8))
            tk.Label(
                row,
                text=JUPITER_ROLE_PERKS.get(role, "No role ability"),
                anchor="w",
                bg=theme.panel_bg,
                fg=theme.body_fg,
                font=(_font_family(), 12),
            ).pack(side="left", fill="x", expand=True)

        ThemedArtButton(
            center,
            text="Enter Zombie Tower",
            width=260,
            height=50,
            palette="selected",
            text_scale=0.5,
            command=self._show_jupiter_travel_animation,
        ).pack(pady=(14, 4))

    def _show_jupiter_travel_animation(self) -> None:
        self._screen = "jupiter_animation"
        self.clear()
        title = ttk.Label(
            self._ui,
            text="ENTERING ZOMBIE TOWER",
            style="Title.TLabel",
        )
        title.pack(pady=(14, 4))
        canvas = tk.Canvas(
            self._ui,
            width=720,
            height=360,
            bg="#071328",
            highlightthickness=0,
            bd=0,
        )
        canvas.pack(fill="both", expand=True, padx=16, pady=8)
        status = ttk.Label(
            self._ui,
            text="The crew is entering the Zombie Tower...",
            style="Body.TLabel",
        )
        status.pack(pady=(0, 14))

        rng = random.Random(2011)
        stars = [
            (rng.random(), rng.random(), rng.choice((1, 1, 2)))
            for _ in range(36)
        ]
        crew = self.players[: self._zombie_human_count]
        frames = 48
        frame_delay_ms = 65

        def draw_keis(x: float, y: float, scale: float) -> None:
            head = 14 * scale
            body = 18 * scale
            canvas.create_rectangle(
                x - head,
                y - 28 * scale,
                x + head,
                y - 28 * scale + head,
                fill="#83d96b",
                outline="#d8ffbf",
                width=2,
                tags="scene",
            )
            canvas.create_rectangle(
                x - body / 2,
                y - 14 * scale,
                x + body / 2,
                y + 12 * scale,
                fill="#56a94e",
                outline="#d8ffbf",
                width=2,
                tags="scene",
            )
            canvas.create_rectangle(
                x - 10 * scale,
                y - 23 * scale,
                x - 5 * scale,
                y - 18 * scale,
                fill="#142119",
                outline="",
                tags="scene",
            )
            canvas.create_rectangle(
                x + 5 * scale,
                y - 23 * scale,
                x + 10 * scale,
                y - 18 * scale,
                fill="#142119",
                outline="",
                tags="scene",
            )
            canvas.create_line(
                x - 5 * scale,
                y + 12 * scale,
                x - 12 * scale,
                y + 24 * scale,
                fill="#d8ffbf",
                width=max(2, int(3 * scale)),
                tags="scene",
            )
            canvas.create_line(
                x + 5 * scale,
                y + 12 * scale,
                x + 12 * scale,
                y + 24 * scale,
                fill="#d8ffbf",
                width=max(2, int(3 * scale)),
                tags="scene",
            )
            canvas.create_text(
                x,
                y - 38 * scale,
                text="ZOMBIES",
                fill="#eaffdf",
                font=(_font_family(), max(8, int(9 * scale)), "bold"),
                tags="scene",
            )

        def animate(frame: int) -> None:
            if not canvas.winfo_exists():
                return
            width = max(1, canvas.winfo_width())
            height = max(1, canvas.winfo_height())
            progress = min(1.0, frame / frames)
            canvas.delete("scene")
            canvas.create_rectangle(
                0,
                0,
                width,
                height,
                fill="#071328",
                outline="",
                tags="scene",
            )
            for star_x, star_y, size in stars:
                x = star_x * width
                y = star_y * height
                canvas.create_oval(
                    x,
                    y,
                    x + size,
                    y + size,
                    fill="#d9e8ff",
                    outline="",
                    tags="scene",
                )

            planet_x = width * 0.84
            planet_y = height * 0.5
            planet_radius = min(height * 0.25, 82)
            canvas.create_oval(
                planet_x - planet_radius,
                planet_y - planet_radius,
                planet_x + planet_radius,
                planet_y + planet_radius,
                fill="#d58a48",
                outline="#ffe0a6",
                width=3,
                tags="scene",
            )
            for band, color in enumerate(("#efb66a", "#b96e43", "#f0c77e")):
                band_y = planet_y + (band - 1) * planet_radius * 0.32
                canvas.create_oval(
                    planet_x - planet_radius * 0.68,
                    band_y - planet_radius * 0.11,
                    planet_x + planet_radius * 0.68,
                    band_y + planet_radius * 0.11,
                    fill=color,
                    outline="",
                    tags="scene",
                )
            canvas.create_text(
                planet_x,
                planet_y + planet_radius + 20,
                text="JUPITER",
                fill="#fff0cf",
                font=(_font_family(), 12, "bold"),
                tags="scene",
            )

            ship_final_x = planet_x - planet_radius - 58
            ship_x = 48 + (ship_final_x - 48) * progress
            ship_y = height * 0.58 + math.sin(frame * 0.16) * 5
            flame = 16 + 8 * abs(math.sin(frame * 0.35))
            canvas.create_polygon(
                ship_x - 42,
                ship_y - 10,
                ship_x - 42 - flame,
                ship_y,
                ship_x - 42,
                ship_y + 10,
                fill="#ff985a",
                outline="#ffdb83",
                tags="scene",
            )
            canvas.create_polygon(
                ship_x - 42,
                ship_y - 17,
                ship_x + 24,
                ship_y - 17,
                ship_x + 52,
                ship_y,
                ship_x + 24,
                ship_y + 17,
                ship_x - 42,
                ship_y + 17,
                fill="#dceaff",
                outline="#77d9ff",
                width=3,
                tags="scene",
            )
            visible_crew = min(4, len(crew))
            crew_gap = 14
            crew_start = ship_x - (visible_crew - 1) * crew_gap / 2
            for crew_index, player in enumerate(crew[:visible_crew]):
                visor_colors = {
                    CASEOH_CHARACTER: "#ff985a",
                    OALGO_CHARACTER: "#9ce3a2",
                    SPEED_CHARACTER: "#7ad7ff",
                    KREEKCRAFT_CHARACTER: "#d0a4ff",
                }
                visor = visor_colors.get(player.character, "#ffffff")
                person_x = crew_start + crew_index * crew_gap
                canvas.create_oval(
                    person_x - 5,
                    ship_y - 8,
                    person_x + 5,
                    ship_y + 2,
                    fill=visor,
                    outline="#263650",
                    width=1,
                    tags="scene",
                )
            canvas.create_text(
                ship_x,
                ship_y - 31,
                text=f"{len(crew)} CREW",
                fill="#eef5ff",
                font=(_font_family(), 10, "bold"),
                tags="scene",
            )

            chase_gap = 110 - 45 * progress
            for index in range(2):
                keis_x = ship_x - chase_gap - index * 36
                keis_y = ship_y + 30 + math.sin(frame * 0.2 + index) * 5
                draw_keis(keis_x, keis_y, 0.8)

            status.configure(
                text=(
                    "The Zombies are chasing the crew!"
                    if progress >= 0.35
                    else "The crew is entering the Zombie Tower..."
                )
            )
            if frame < frames:
                self.after(frame_delay_ms, lambda: animate(frame + 1))
            else:
                status.configure(text="The Zombie Tower — the Zombies are closing in!")
                self.after(700, self._begin_jupiter_incident)

        self.after_idle(lambda: animate(0))

    def _begin_jupiter_incident(self) -> None:
        self._match_started_at = time.monotonic()
        self._spawn_zombie()
        self._start_player_roll(self.active)

    def clear(self) -> None:
        self._stop_match_timer()
        self._hide_log_overlay()
        self._hide_target_overlay()
        self._remove_widget_wallpaper(self._ui)
        self._card_faces = []
        self._hand_outer = None
        self._music_volume_label = None
        self.preview = None
        self.preview_status = None
        self._ui_fill = False
        self._ui_front_wallpaper = False
        self._set_screen_bg(_theme().screen_bg)
        for w in self._ui.winfo_children():
            w.destroy()

    def _remove_widget_wallpaper(self, widget: tk.Misc) -> None:
        key = id(widget)
        label = getattr(widget, "_pixel_bg_label", None)
        if label is not None:
            try:
                label.destroy()
            except tk.TclError:
                pass
        self._widget_bg_photos.pop(key, None)
        for attribute in (
            "_pixel_bg_label",
            "_pixel_bg_size",
            "_pixel_bg_tint",
            "_pixel_bg_tint_wanted",
            "_pixel_bg_ready",
            "_pixel_bg_bound",
        ):
            if hasattr(widget, attribute):
                delattr(widget, attribute)

    def _relayout_ui(self) -> None:
        if not hasattr(self, "container"):
            return
        cw = max(self.container.winfo_width(), 200)
        ch = max(self.container.winfo_height(), 200)
        self._layout_ui_window(cw, ch)

    def _install_widget_wallpaper(self, widget: tk.Misc, tint: str | None = None) -> None:
        """Place a single theme wallpaper behind a widget's children (idempotent)."""
        color = tint or self._bg_tint or _theme().screen_bg
        widget._pixel_bg_tint_wanted = color  # type: ignore[attr-defined]

        def _paint(_event: tk.Event | None = None) -> None:
            if getattr(widget, "_pixel_bg_painting", False):
                return
            try:
                if not widget.winfo_exists():
                    return
            except tk.TclError:
                return
            w = max(widget.winfo_width(), 2)
            h = max(widget.winfo_height(), 2)
            if w < 2 or h < 2:
                return
            paint_tint = (
                getattr(widget, "_pixel_bg_tint_wanted", None)
                or self._bg_tint
                or _theme().screen_bg
            )
            size = (w, h)
            if (
                size == getattr(widget, "_pixel_bg_size", None)
                and paint_tint == getattr(widget, "_pixel_bg_tint", None)
                and getattr(widget, "_pixel_bg_ready", False)
            ):
                return

            widget._pixel_bg_painting = True  # type: ignore[attr-defined]
            try:
                photo = generate_theme_wallpaper(_theme(), w, h, tint=paint_tint)
                self._widget_bg_photos[id(widget)] = photo
                if isinstance(widget, tk.Canvas):
                    widget.delete("wallpaper")
                    widget.create_image(
                        0, 0, anchor="nw", image=photo, tags="wallpaper"
                    )
                    widget.tag_lower("wallpaper")
                    if widget.find_withtag("label"):
                        widget.tag_raise("label")
                    widget.configure(bg=paint_tint)
                else:
                    existing = getattr(widget, "_pixel_bg_label", None)
                    if existing is not None:
                        try:
                            if existing.winfo_exists():
                                existing.configure(image=photo, bg=paint_tint)
                                existing.lower()
                                widget._pixel_bg_size = size  # type: ignore[attr-defined]
                                widget._pixel_bg_tint = paint_tint  # type: ignore[attr-defined]
                                widget._pixel_bg_ready = True  # type: ignore[attr-defined]
                                return
                        except tk.TclError:
                            pass
                    label = tk.Label(
                        widget, image=photo, bd=0, highlightthickness=0, bg=paint_tint
                    )
                    # Assign before place() so re-entrant Configure won't spawn another label.
                    widget._pixel_bg_label = label  # type: ignore[attr-defined]
                    label.place(x=0, y=0, relwidth=1, relheight=1)
                    label.lower()
                widget._pixel_bg_size = size  # type: ignore[attr-defined]
                widget._pixel_bg_tint = paint_tint  # type: ignore[attr-defined]
                widget._pixel_bg_ready = True  # type: ignore[attr-defined]
            finally:
                widget._pixel_bg_painting = False  # type: ignore[attr-defined]

        if not getattr(widget, "_pixel_bg_bound", False):
            widget.bind("<Configure>", _paint, add="+")
            widget._pixel_bg_bound = True  # type: ignore[attr-defined]
        self.after_idle(_paint)

    def _wallpaper_frame(self, parent: tk.Misc, tint: str, *, wallpaper: bool = False) -> tk.Frame:
        """Plain frame by default; set wallpaper=True for a single background layer."""
        frame = tk.Frame(parent, bg=tint)
        if wallpaper:
            self._install_widget_wallpaper(frame, tint)
        return frame

    def _menu_text(
        self,
        parent: tk.Misc,
        text: str,
        tint: str,
        *,
        fg: str,
        size: int,
        bold: bool = False,
        wraplength: int = 0,
        pady: int | tuple[int, int] = 0,
    ) -> tk.Canvas:
        """Title/body text — no per-label wallpaper (avoids tiled re-renders)."""
        family = _font_family()
        font: tuple = (family, size, "bold") if bold else (family, size)
        cv = tk.Canvas(parent, highlightthickness=0, bd=0, bg=tint, borderwidth=0)
        cv.create_text(
            0,
            0,
            text=text,
            fill=fg,
            font=font,
            width=wraplength if wraplength > 0 else 0,
            justify=tk.CENTER,
            anchor="nw",
            tags="label",
        )
        bbox = cv.bbox("label")
        if bbox is not None:
            cv.configure(width=max(1, bbox[2] - bbox[0]), height=max(1, bbox[3] - bbox[1]))
        cv.pack(pady=pady)
        return cv

    def _set_menu_text(
        self,
        canvas: tk.Canvas | None,
        text: str,
        *,
        wraplength: int = 0,
    ) -> None:
        if canvas is None:
            return
        try:
            if not canvas.winfo_exists():
                return
        except tk.TclError:
            return
        canvas.itemconfigure("label", text=text, width=wraplength if wraplength > 0 else 0)
        bbox = canvas.bbox("label")
        if bbox is not None:
            canvas.configure(
                width=max(1, bbox[2] - bbox[0]),
                height=max(1, bbox[3] - bbox[1]),
            )
        canvas.tag_raise("label")

    def _open_menu_panel(self, tint: str) -> tk.Frame:
        """
        One full-window animated wallpaper behind the centered menu content.
        """
        self._ui_fill = True
        self._ui_front_wallpaper = True
        self.after_idle(self._relayout_ui)
        self._ui.configure(bg=tint)
        panel = self._wallpaper_frame(self._ui, tint, wallpaper=True)
        panel.pack(fill="both", expand=True)
        panel.grid_rowconfigure(0, weight=1)
        panel.grid_rowconfigure(2, weight=1)
        panel.grid_columnconfigure(0, weight=1)
        # Plain host so text/rows don't each spawn a wallpaper. Panel art shows
        # through the empty grid rows above and below the content.
        host = self._wallpaper_frame(panel, tint, wallpaper=False)
        host.grid(row=1, column=0)
        return host

    def _release_overlay_host(self) -> None:
        if self._target_overlay is None and self._log_overlay is None:
            self._overlay_host.place_forget()

    def _on_escape_overlay(self, _event: tk.Event | None = None) -> str:
        if self._log_overlay is not None:
            self._hide_log_overlay()
            return "break"
        if self._target_overlay is not None:
            self._hide_target_overlay()
            self.pending_card = None
            return "break"
        return "break"

    def _get_bot_photo(self, size: int) -> tk.PhotoImage | None:
        if not BOT_ICON_PATH.exists():
            return None
        size = max(24, size)
        if size in self._bot_photo_cache:
            return self._bot_photo_cache[size]
        if HAS_PIL:
            img = Image.open(BOT_ICON_PATH).convert("RGBA")
            img = img.resize((size, size), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(img)
        else:
            photo = tk.PhotoImage(file=str(BOT_ICON_PATH))
            if photo.width() > size:
                factor = max(1, photo.width() // size)
                photo = photo.subsample(factor, factor)
        self._bot_photo_cache[size] = photo
        return photo

    def _get_status_icon(self, status: str) -> tk.PhotoImage:
        if status not in STATUS_ICON_FILES:
            raise ValueError(f"Unknown status icon: {status}")
        if status not in self._status_icon_cache:
            icon_path = PROJECT_ROOT / STATUS_ICON_FILES[status]
            photo = tk.PhotoImage(master=self, file=str(icon_path))
            self._status_icon_cache[status] = photo.zoom(7, 7).subsample(4, 4)
        return self._status_icon_cache[status]

    def _draw_target_dim(self, _event: tk.Event | None = None) -> None:
        if self._target_overlay is None:
            return
        w = self._target_overlay.winfo_width()
        h = self._target_overlay.winfo_height()
        if w < 2 or h < 2:
            return
        self._target_overlay.delete("dim")
        # Dark dim — not solid black; game still faintly visible behind
        self._target_overlay.create_rectangle(
            0,
            0,
            w,
            h,
            fill="#0a0c0b",
            stipple="gray50",
            outline="",
            tags="dim",
        )

    def _hide_target_overlay(self) -> None:
        for child in list(self._overlay_host.winfo_children()):
            if child is self._log_overlay or child is self._log_panel:
                continue
            child.destroy()
        self._target_overlay = None
        self._target_row = None
        self._target_buttons = []
        self._target_canvas = None
        self._target_window = None
        self._release_overlay_host()

    def _draw_log_dim(self, _event: tk.Event | None = None) -> None:
        """Unused for fullscreen log; kept for resize hook compatibility."""
        return

    def _layout_log_panel(self, _event: tk.Event | None = None) -> None:
        if self._log_panel is None:
            return
        try:
            w = self._log_panel.winfo_width()
            h = self._log_panel.winfo_height()
        except tk.TclError:
            return
        if w < 40 or h < 40:
            return
        theme = _theme()
        fill, accent, _text = theme.cards.normal
        scale = max(2, min(w, h) // 80)
        self._log_panel.delete("frame")
        # Draw frame under content via temporary tag, then lower
        # Use a helper canvas layer: redraw by creating tagged shapes
        items_before = set(self._log_panel.find_all())
        _draw_card_frame(self._log_panel, scale, scale, w - scale, h - scale, fill, accent, scale)
        for item in self._log_panel.find_all():
            if item not in items_before:
                self._log_panel.itemconfigure(item, tags=("frame",))
        self._log_panel.tag_lower("frame")
        if self._log_inner_id is not None:
            inset = 6 * scale
            self._log_panel.coords(self._log_inner_id, w // 2, h // 2)
            self._log_panel.itemconfigure(
                self._log_inner_id,
                width=max(40, w - 2 * inset),
                height=max(40, h - 2 * inset),
            )

    def _hide_log_overlay(self) -> None:
        shells = []
        for w in (self._log_panel, self._log_overlay):
            if w is not None and w not in shells:
                shells.append(w)
        for w in shells:
            try:
                w.destroy()
            except tk.TclError:
                pass
        self._log_panel = None
        self._log_overlay = None
        self._log_inner_id = None
        self.log = None
        self._log_title_label = None
        self._log_inspector_button = None
        self._release_overlay_host()

    def _show_log_overlay(self) -> None:
        if not self.enable_game_log:
            return
        play_sfx(SFX_UI_CLICK)
        self._hide_target_overlay()
        self._hide_log_overlay()
        self._raise_overlay_layer()
        theme = _theme()
        fill, accent, _text_color = theme.cards.normal

        # Fullscreen shell — no separate dim layer
        shell = tk.Canvas(
            self._overlay_host,
            highlightthickness=0,
            bd=0,
            bg=theme.log_bg,
        )
        shell.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._log_overlay = shell
        self._log_panel = shell
        self._log_view = "log"

        inner = tk.Frame(shell, bg=theme.log_bg)
        self._log_inner_id = shell.create_window(0, 0, window=inner, anchor="center")

        header = tk.Frame(inner, bg=theme.log_bg)
        header.pack(fill="x", padx=16, pady=(14, 8))
        self._log_title_label = tk.Label(
            header,
            text="GAME LOG",
            fg=accent,
            bg=theme.log_bg,
            font=(_font_family(), 20, "bold"),
        )
        self._log_title_label.pack(side="left")
        PixelCloseButton(
            header,
            command=self._hide_log_overlay,
            size=LOG_CLOSE_SIZE,
            bg=theme.log_bg,
        ).pack(side="right")

        log_frame = tk.Frame(inner, bg=theme.log_bg)
        log_frame.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        scrollbar = tk.Scrollbar(
            log_frame, bg=theme.scale_trough, troughcolor=theme.log_bg
        )
        scrollbar.pack(side="right", fill="y")

        self.log = tk.Text(
            log_frame,
            bg=theme.log_bg,
            fg=theme.log_fg,
            insertbackground=theme.log_fg,
            font=(_font_family(), 12),
            relief="flat",
            wrap="word",
            state="disabled",
            yscrollcommand=scrollbar.set,
            padx=12,
            pady=12,
        )
        self.log.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.log.yview)
        shell.bind("<KeyPress>", self._on_log_keypress)
        shell.focus_set()
        self._render_game_log()

        # Music volume — bottom of log menu
        vol_row = tk.Frame(inner, bg=theme.log_bg)
        vol_row.pack(fill="x", padx=16, pady=(0, 14))
        if self.show_deck_inspector:
            self._log_inspector_button = ThemedArtButton(
                vol_row,
                text="Player Decks & Cooldowns",
                command=self._toggle_log_inspector,
                width=280,
                height=42,
                palette="normal",
                text_scale=0.55,
            )
            self._log_inspector_button.pack(pady=(0, 8))
        pct = int(round(get_bgm_volume() * 100))
        self._music_volume_label = tk.Label(
            vol_row,
            text=f"Music  {pct}%",
            fg=theme.log_fg,
            bg=theme.log_bg,
            font=(_font_family(), 12),
            anchor="w",
        )
        self._music_volume_label.pack(fill="x", pady=(0, 4))
        vol_var = tk.DoubleVar(value=float(pct))
        ttk.Scale(
            vol_row,
            from_=0,
            to=100,
            orient="horizontal",
            variable=vol_var,
            command=self._on_bgm_volume,
        ).pack(fill="x")

        shell.bind("<Configure>", self._layout_log_panel)
        self.after_idle(self._layout_log_panel)
        self._raise_overlay_layer()

    def _toggle_log_inspector(self) -> None:
        if not self.show_deck_inspector or self.log is None:
            return
        play_sfx(SFX_UI_CLICK)
        if self._log_view == "decks":
            self._log_view = "log"
            title = "GAME LOG"
            button_text = "Player Decks & Cooldowns"
        else:
            self._log_view = "decks"
            title = "PLAYER DECKS & COOLDOWNS"
            button_text = "Back to Game Log"
        if self._log_title_label is not None:
            self._log_title_label.configure(text=title)
        if self._log_inspector_button is not None:
            self._log_inspector_button.set_text(button_text)
        self._render_game_log()

    def _player_deck_overview(self) -> str:
        lines: list[str] = []
        for player in self.players:
            player_state = " — OUT" if not player.alive else ""
            lines.append(f"{player.name}{player_state}")
            if not player.hand:
                lines.append("  No cards in hand.")
                continue
            for card in player.hand:
                if card_is_cooling(player, card):
                    remaining = max(
                        card.cooldown_remaining,
                        player.freeze_cooldown_turns.get(card.id, 0),
                    )
                    if remaining > 0:
                        unit = "turn" if remaining == 1 else "turns"
                        status = f"COOLDOWN — {remaining} {unit} remaining"
                    elif card.freeze and card.id in player.freeze_card_cooling_ids:
                        status = "COOLDOWN — freeze active"
                    else:
                        status = "COOLDOWN"
                else:
                    status = "READY"
                lines.append(f"  {card.label()} [{status}]")
            lines.append("")
        return "\n".join(lines).rstrip() or "No players in this match."

    def _target_subtitle(self, card: Card, target_idx: int) -> str:
        if (
            self.game_mode == ZOMBIES_MODE
            and target_idx in self._zombie_indices
        ):
            return "attack Zombies"
        if self.game_mode == ZOMBIES_MODE and card.cure:
            return "cure you" if target_idx == self.active else "cure player"
        if card.lullaby:
            return "chance to stun"
        if card.smoke:
            return "Smoke mark"
        if (
            self.team_mode
            and target_idx != self.active
            and self.team_assignments[target_idx] == self.team_assignments[self.active]
        ):
            return "cure teammate" if card.cure else "heal teammate"
        if card.cure and target_idx == self.active:
            return "cure you"
        if card.heal_any and target_idx == self.active:
            return "heal you"
        if card.heal_any:
            return "heal target"
        if target_idx == self.active:
            return "heal you"
        return "attack"

    def _card_target_indices(self, card: Card) -> list[int]:
        """Return valid targets, keeping self-only cards out of the chooser."""
        if self.game_mode == ZOMBIES_MODE:
            human_count = self._zombie_human_count
            living_players = [
                i for i in range(human_count) if self.players[i].alive
            ]
            if card.heal_any or card.cure:
                return living_players
            has_zombie_effect = (
                card.damage > 0
                or card.poisons
                or card.lava
                or card.reaper
                or card.vampire
                or card.freeze
                or card.gamble
                or card.lullaby
                or card.smoke
                or card.roulette
            )
            if has_zombie_effect:
                return [
                    i
                    for i in sorted(self._zombie_indices)
                    if self.players[i].alive
                ]
            return [self.active] if self.players[self.active].alive else []
        if self.team_mode:
            team = self.team_assignments[self.active]
            teammates = [
                i for i, player in enumerate(self.players)
                if player.alive and self.team_assignments[i] == team
            ]
            if card.cure:
                return teammates
            if card.heal_any:
                return [
                    i for i, player in enumerate(self.players) if player.alive
                ]
            _, heal = effective_card_stats(card)
            has_target_effect = (
                card.damage > 0
                or card.steals
                or card.heavy_hit
                or card.poisons
                or card.lava
                or card.reaper
                or card.vampire
                or card.freeze
                or card.gamble
                or card.lullaby
                or card.smoke
            )
            if not has_target_effect:
                return teammates if heal > 0 else [self.active]
            opponents = [
                i for i, player in enumerate(self.players)
                if i != self.active
                and player.alive
                and self.team_assignments[i] != team
            ]
            if heal > 0:
                return opponents + [
                    i for i in teammates if i != self.active
                ]
            return opponents or [self.active]
        if card.heal_any:
            return [i for i, player in enumerate(self.players) if player.alive]
        if not (
            card.heal_any
            or card.damage > 0
            or card.steals
            or card.heavy_hit
            or card.poisons
            or card.lava
            or card.reaper
            or card.freeze
            or card.gamble
            or card.lullaby
            or card.smoke
        ):
            return [self.active]
        opponents = [
            i for i, player in enumerate(self.players)
            if i != self.active and player.alive
        ]
        return opponents or [self.active]

    def _layout_target_buttons(self, _event: tk.Event | None = None) -> None:
        if not self._target_buttons or self._target_row is None:
            return
        fw = self._target_row.winfo_width()
        fh = self._target_row.winfo_height()
        if fw < TARGET_MIN or fh < TARGET_MIN:
            return
        n = len(self._target_buttons)
        if n > 4:
            gap = max(CARD_GAP_MIN, fw // 60)
            columns = max(1, (fw + gap) // (TARGET_MIN + gap))
            rows = (n + columns - 1) // columns
            content_height = rows * (TARGET_MIN + gap) - gap
            self._target_row.configure(height=content_height)
            if self._target_canvas is not None and self._target_window is not None:
                self._target_canvas.itemconfigure(
                    self._target_window, height=content_height
                )
                self._target_canvas.configure(
                    scrollregion=self._target_canvas.bbox("all")
                )
            for i, btn in enumerate(self._target_buttons):
                btn.set_size(TARGET_MIN)
                btn.place(
                    x=(i % columns) * (TARGET_MIN + gap),
                    y=(i // columns) * (TARGET_MIN + gap),
                    width=TARGET_MIN,
                    height=TARGET_MIN,
                )
            return
        size, gap = target_size_for_area(fw, fh, n)
        total_w = n * size + gap * max(0, n - 1)
        start_x = max(0, (fw - total_w) // 2)
        y = max(0, (fh - size) // 2)
        for i, btn in enumerate(self._target_buttons):
            btn.set_size(size)
            btn.place(x=start_x + i * (size + gap), y=y, width=size, height=size)

    def _show_target_overlay(self, card: Card) -> None:
        self._hide_log_overlay()
        self._hide_target_overlay()
        self._raise_overlay_layer()
        self._target_overlay = tk.Canvas(
            self._overlay_host,
            highlightthickness=0,
            bd=0,
            bg=_theme().overlay_bg,
        )
        self._target_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._target_overlay.bind("<Configure>", self._draw_target_dim)
        self.after_idle(self._draw_target_dim)

        panel = tk.Frame(
            self._overlay_host,
            bg=_theme().panel_bg,
            highlightbackground=_theme().panel_border,
            highlightthickness=2,
            padx=20,
            pady=16,
        )
        panel.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            panel,
            text=f"Choose target for {card.name}",
            fg=_theme().title_fg,
            bg=_theme().panel_bg,
            font=(_font_family(), 14, "bold"),
        ).pack(pady=(0, 12))

        target_indices = self._card_target_indices(card)
        target_container = tk.Frame(panel, bg=_theme().panel_bg)
        target_container.pack()
        target_canvas = tk.Canvas(
            target_container,
            width=560,
            height=220,
            highlightthickness=0,
            bd=0,
            bg=_theme().panel_bg,
        )
        target_canvas.pack(side="left")
        if len(target_indices) > 4:
            target_scrollbar = ttk.Scrollbar(
                target_container,
                orient="vertical",
                command=target_canvas.yview,
            )
            target_scrollbar.pack(side="right", fill="y")
            target_canvas.configure(yscrollcommand=target_scrollbar.set)
        self._target_row = tk.Frame(target_canvas, bg=_theme().panel_bg)
        target_window = target_canvas.create_window(
            (0, 0),
            window=self._target_row,
            anchor="nw",
            width=560,
            height=220,
        )
        self._target_canvas = target_canvas
        self._target_window = target_window
        self._target_buttons = []

        for i in target_indices:
            p = self.players[i]
            btn = RoundedTargetButton(
                self._target_row,
                p,
                self._target_subtitle(card, i),
                is_self=(i == self.active),
                bot_photo_getter=self._get_bot_photo,
                team_name=(
                    self.team_display_names.get(
                        self.team_assignments[i], self.team_assignments[i]
                    )
                    if self.team_mode
                    else None
                ),
                command=(lambda idx=i: self.confirm_play(idx)),
            )
            self._target_buttons.append(btn)

        def update_target_scroll_region(event: tk.Event) -> None:
            target_canvas.itemconfigure(target_window, height=event.height)
            target_canvas.configure(scrollregion=target_canvas.bbox("all"))
            self._layout_target_buttons()

        def resize_target_row(event: tk.Event) -> None:
            target_canvas.itemconfigure(target_window, width=event.width)
            self._layout_target_buttons()

        self._target_row.bind("<Configure>", update_target_scroll_region)
        target_canvas.bind("<Configure>", resize_target_row)
        self.after_idle(self._layout_target_buttons)
        self._raise_overlay_layer()

    def _snapshot_hp(self) -> list[int]:
        return [p.hp for p in self.players]

    def _change_survival_balance(
        self, player_idx: int, amount: int, reason: str
    ) -> bool:
        if (
            self.game_mode != SURVIVAL_DRAFT_MODE
            or not 0 <= player_idx < len(self.players)
        ):
            return False
        player = self.players[player_idx]
        try:
            balance = self._survival_store.adjust_balance(player.name, amount)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror(
                "Jelly Bean Save Error",
                f"Could not save {player.name}'s balance:\n{exc}",
                parent=self,
            )
            return False
        player.jelly_beans = balance
        self._survival_balances[player.name.casefold()] = balance
        self.append_log(
            f"{player.name} {reason}; balance is now {balance} Jelly Beans."
        )
        return True

    def _award_survival_kill(self, source_idx: int, target_idx: int) -> None:
        if (
            self.game_mode != SURVIVAL_DRAFT_MODE
            or source_idx == target_idx
            or not 0 <= target_idx < len(self.players)
            or self.players[target_idx].alive
            or target_idx in self._survival_kill_awarded
        ):
            return
        if self._change_survival_balance(source_idx, 50, "earns 50 Jelly Beans"):
            self._survival_kill_awarded.add(target_idx)

    def _award_survival_kills(
        self, before_hp: list[int], source_idx: int
    ) -> None:
        for target_idx, player in enumerate(self.players):
            if (
                target_idx < len(before_hp)
                and target_idx != source_idx
                and before_hp[target_idx] > 0
                and not player.alive
            ):
                self._award_survival_kill(source_idx, target_idx)

    def _award_survival_match_win(self, winner: str | None) -> None:
        if (
            self.game_mode != SURVIVAL_DRAFT_MODE
            or winner is None
            or self._survival_match_awarded
        ):
            return
        winner_idx = next(
            (
                index
                for index, player in enumerate(self.players)
                if player.name == winner and player.alive
            ),
            None,
        )
        if winner_idx is not None and self._change_survival_balance(
            winner_idx, 100, "wins and earns 100 Jelly Beans"
        ):
            self._survival_match_awarded = True

    def _record_new_deaths(self, before_hp: list[int], cause: str) -> None:
        for index, player in enumerate(self.players):
            if index >= len(before_hp):
                break
            if before_hp[index] > 0 and not player.alive:
                self._death_causes.setdefault(index, cause)

    def _record_match_action_damage(
        self, before_hp: list[int], source_idx: int
    ) -> None:
        if not self.__dict__.get("_leaderboard_pending", False):
            return
        for target_idx, player in enumerate(self.players):
            if target_idx >= len(before_hp):
                break
            damage = before_hp[target_idx] - player.hp
            if damage > 0:
                self._record_match_damage(source_idx, target_idx, damage)

    def _record_match_damage(
        self, source_idx: int, target_idx: int, amount: int
    ) -> None:
        if (
            not self._leaderboard_pending
            or amount <= 0
            or source_idx == target_idx
            or source_idx < 0
            or target_idx < 0
            or source_idx >= len(self.players)
            or target_idx >= len(self.players)
        ):
            return
        if (
            self.team_mode
            and len(self.team_assignments) == len(self.players)
            and self.team_assignments[source_idx] == self.team_assignments[target_idx]
        ):
            return
        self._match_damage[source_idx] += amount
        if not self.players[target_idx].alive:
            self._match_kills[source_idx] += 1

    def _record_match_leaderboard(self, winner: str | None) -> None:
        if not self._leaderboard_pending:
            return

        winning_team: str | None = None
        winning_indices: set[int] = set()
        if self.team_mode and len(self.team_assignments) == len(self.players):
            living_teams = {
                self.team_assignments[index]
                for index, player in enumerate(self.players)
                if player.alive
            }
            if len(living_teams) == 1:
                winning_team = next(iter(living_teams))
                winning_indices = {
                    index
                    for index, team in enumerate(self.team_assignments)
                    if team == winning_team
                }
        elif winner is not None:
            winning_indices = {
                index
                for index, player in enumerate(self.players)
                if player.alive and player.name == winner
            }

        records = [
            (
                player.name,
                index in winning_indices,
                self._match_kills[index],
                self._match_damage[index],
            )
            for index, player in enumerate(self.players)
        ]
        self._leaderboard_pending = False
        try:
            self._leaderboard_store.record_match(
                records,
                teams=self.team_mode,
            )
        except (OSError, sqlite3.Error) as exc:
            messagebox.showerror(
                "Leaderboard Error",
                f"Could not save this match's leaderboard stats:\n{exc}",
                parent=self,
            )

    def _mix_hex(self, a: str, b: str, t: float) -> str:
        t = max(0.0, min(1.0, t))
        ar = a.lstrip("#")
        br = b.lstrip("#")
        rgb = [
            int(int(ar[i : i + 2], 16) * (1 - t) + int(br[i : i + 2], 16) * t)
            for i in (0, 2, 4)
        ]
        return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"

    def _show_hp_floaters(self, before_hp: list[int]) -> bool:
        """Spawn floating +/- HP numbers over HUD chips. Returns True if any spawned."""
        if not self._hud_chips or not self._hud_bar:
            return False
        tint = self._bg_tint or _theme().screen_bg
        self._hud_bar.update_idletasks()
        spawned = False
        for i, chip in enumerate(self._hud_chips):
            if i >= len(self.players) or i >= len(before_hp):
                break
            try:
                chip._draw()
            except tk.TclError:
                continue
            delta = self.players[i].hp - before_hp[i]
            if delta == 0:
                continue
            spawned = True
            amount = abs(delta)
            is_heal = delta > 0
            text = f"+{amount}" if is_heal else f"-{amount}"
            color = "#2ecc71" if is_heal else "#e74c3c"
            try:
                x = chip.winfo_x() + chip.winfo_width() // 2
                y = chip.winfo_y() + 8
            except tk.TclError:
                continue
            lbl = tk.Label(
                self._hud_bar,
                text=text,
                fg=color,
                bg=tint,
                font=(_font_family(), 22, "bold"),
            )
            lbl.place(x=x, y=y, anchor="s")
            self._animate_floater(lbl, y, color, tint)
        return spawned

    def _animate_floater(
        self,
        label: tk.Label,
        start_y: int,
        color: str,
        tint: str,
        *,
        steps: int = 24,
        step_ms: int = 30,
    ) -> None:
        def tick(step: int = 0) -> None:
            try:
                if not label.winfo_exists():
                    return
            except tk.TclError:
                return
            if step >= steps:
                try:
                    label.destroy()
                except tk.TclError:
                    pass
                return
            t = step / max(1, steps - 1)
            # Rise and fade toward background tint
            label.place_configure(y=start_y - int(step * 2.4))
            label.configure(fg=self._mix_hex(color, tint, t * 0.85))
            self.after(step_ms, lambda: tick(step + 1))

        tick(0)

    def _complete_play(self, *, resolve_delay_ms: int | None = None) -> None:
        self.pending_card = None
        self.pending_target_idx = None
        self._busy = True
        self._borrows, return_logs = return_expired_borrows(
            self.players, self.active, self._borrows
        )
        for line in return_logs:
            self.append_log("  " + line)
        for line in tick_turn_cooldowns(self.players, self.active):
            self.append_log("  " + line)
        delay = TURN_DELAY_MS if resolve_delay_ms is None else resolve_delay_ms
        self.after(delay, self.after_resolve)

    def _layout_hand_cards(self, _event: tk.Event | None = None) -> None:
        if not self._card_faces or self._hand_outer is None:
            return
        fw = self._hand_outer.winfo_width()
        fh = self._hand_outer.winfo_height()
        if fw < CARD_MIN_W or fh < CARD_MIN_W:
            return

        n = len(self._card_faces)
        # At most half the hand per row (2-row grid when 2+ cards).
        cols = max(1, (n + 1) // 2)
        rows = 1 if n <= 1 else 2
        gap = max(CARD_GAP_MIN, fw // 80)
        card_w, card_h = card_size_for_area(fw, fh, n, columns=cols, rows=rows)

        row_counts = [min(cols, n)]
        if rows > 1:
            row_counts.append(n - row_counts[0])

        total_h = rows * card_h + gap * max(0, rows - 1)
        start_y = max(0, (fh - total_h) // 2)
        idx = 0
        for r, count in enumerate(row_counts):
            if count <= 0:
                continue
            total_w = count * card_w + gap * max(0, count - 1)
            start_x = max(0, (fw - total_w) // 2)
            y = start_y + r * (card_h + gap)
            for c in range(count):
                face = self._card_faces[idx]
                face.set_size(card_w, card_h)
                face.place(
                    x=start_x + c * (card_w + gap),
                    y=y,
                    width=card_w,
                    height=card_h,
                )
                idx += 1

    def show_main_menu(self) -> None:
        self._screen = "main_menu"
        self.clear()
        theme = _theme()
        tint = theme.screen_bg
        center = self._open_menu_panel(tint)

        self._menu_text(
            center,
            "CRASH OUT",
            tint,
            fg=theme.title_fg,
            size=36,
            bold=True,
        )
        self._menu_text(
            center,
            "Choose Play to set up your next game.",
            tint,
            fg=theme.body_fg,
            size=16,
            pady=(10, 22),
        )
        ThemedArtButton(
            center,
            text="Play",
            width=260,
            height=58,
            palette="selected",
            text_scale=0.65,
            command=self.show_setup,
        ).pack(pady=8)
        ThemedArtButton(
            center,
            text="Updates",
            width=240,
            height=48,
            palette="normal",
            text_scale=0.55,
            command=self.show_updates,
        ).pack(pady=8)
        ThemedArtButton(
            center,
            text="Leaderboards",
            width=240,
            height=48,
            palette="normal",
            text_scale=0.55,
            command=self.show_leaderboards,
        ).pack(pady=8)

        volume_row = self._wallpaper_frame(center, tint)
        volume_row.pack(fill="x", padx=34, pady=(18, 8))
        pct = int(round(get_bgm_volume() * 100))
        self._music_volume_label = tk.Label(
            volume_row,
            text=f"Music volume  {pct}%",
            fg=theme.body_fg,
            bg=tint,
            font=(_font_family(), 13, "bold"),
        )
        self._music_volume_label.pack(pady=(0, 4))
        self._main_menu_volume_var = tk.DoubleVar(value=float(pct))
        ttk.Scale(
            volume_row,
            from_=0,
            to=100,
            orient="horizontal",
            variable=self._main_menu_volume_var,
            command=self._on_bgm_volume,
            style="Green.Horizontal.TScale",
            length=300,
        ).pack(fill="x", padx=14)

    def show_leaderboards(self, metric: str | None = None) -> None:
        if metric is not None:
            self._leaderboard_metric = metric
        metric = self._leaderboard_metric
        metric_labels = {"wins": "Wins", "kills": "Kills", "damage": "Damage"}
        next_metrics = {"wins": "kills", "kills": "damage", "damage": "wins"}
        if metric not in metric_labels:
            metric = self._leaderboard_metric = "wins"
        try:
            entries = self._leaderboard_store.entries(metric)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror(
                "Leaderboard Error",
                f"Could not load the leaderboard:\n{exc}",
                parent=self,
            )
            self.show_main_menu()
            return

        self._screen = "leaderboards"
        self.clear()
        theme = _theme()
        tint = theme.screen_bg
        center = self._open_menu_panel(tint)
        self._menu_text(
            center,
            f"{metric_labels[metric].upper()} LEADERBOARD",
            tint,
            fg=theme.title_fg,
            size=30,
            bold=True,
            pady=(0, 12),
        )
        table_frame = self._wallpaper_frame(center, tint)
        table_frame.pack(fill="both", expand=True, padx=24, pady=(0, 10))
        tree = ttk.Treeview(
            table_frame,
            columns=("name", "solo", "teams"),
            show="headings",
            selectmode="browse",
            height=14,
        )
        tree.heading("name", text="Player")
        tree.heading("solo", text=f"Solo {metric_labels[metric]}")
        tree.heading("teams", text=f"Teams {metric_labels[metric]}")
        tree.column("name", width=260, anchor="w")
        tree.column("solo", width=150, anchor="center")
        tree.column("teams", width=150, anchor="center")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        solo_attribute = f"solo_{metric}"
        team_attribute = f"team_{metric}"
        for entry in entries:
            tree.insert(
                "",
                "end",
                values=(
                    entry.name,
                    getattr(entry, solo_attribute),
                    getattr(entry, team_attribute),
                ),
            )
        self._leaderboard_tree = tree

        controls = self._wallpaper_frame(center, tint)
        controls.pack(pady=(4, 0))
        ThemedArtButton(
            controls,
            "Remove Selected Name",
            command=self._delete_selected_leaderboard_player,
            width=220,
            height=46,
            palette="poison",
        ).pack(side="left", padx=6)
        next_metric = next_metrics[metric]
        ThemedArtButton(
            controls,
            f"Show {metric_labels[next_metric]}",
            command=lambda: self.show_leaderboards(next_metric),
            width=190,
            height=46,
            palette="selected",
        ).pack(side="left", padx=6)
        ThemedArtButton(
            controls,
            "Back",
            command=self.show_main_menu,
            width=110,
            height=46,
            palette="normal",
        ).pack(side="left", padx=6)

    def _delete_selected_leaderboard_player(self) -> None:
        tree = getattr(self, "_leaderboard_tree", None)
        if tree is None or not tree.selection():
            messagebox.showinfo(
                "Remove Player",
                "Select a player name to remove.",
                parent=self,
            )
            return
        selected = tree.selection()[0]
        name = str(tree.item(selected, "values")[0])
        if not messagebox.askyesno(
            "Remove Player",
            f"Remove {name} and all of their leaderboard stats?",
            parent=self,
        ):
            return
        try:
            self._leaderboard_store.delete_player(name)
        except (OSError, sqlite3.Error) as exc:
            messagebox.showerror(
                "Leaderboard Error",
                f"Could not remove {name}:\n{exc}",
                parent=self,
            )
            return
        self.show_leaderboards(self._leaderboard_metric)

    def show_updates(self) -> None:
        self._screen = "updates"
        self.clear()
        theme = _theme()
        tint = theme.screen_bg
        center = self._open_menu_panel(tint)

        self._menu_text(
            center,
            "UPDATE HISTORY",
            tint,
            fg=theme.title_fg,
            size=28,
            bold=True,
            pady=(0, 14),
        )
        history_frame = self._wallpaper_frame(center, tint)
        history_frame.pack(fill="both", expand=True, padx=24, pady=(0, 12))
        history = tk.Text(
            history_frame,
            width=72,
            height=16,
            wrap="word",
            bg=theme.panel_bg,
            fg=theme.body_fg,
            insertbackground=theme.body_fg,
            relief="flat",
            padx=14,
            pady=10,
            font=(_font_family(), 12),
        )
        scrollbar = ttk.Scrollbar(
            history_frame, orient="vertical", command=history.yview
        )
        history.configure(yscrollcommand=scrollbar.set)
        history.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        history.tag_configure(
            "version",
            foreground=theme.title_fg,
            font=(_font_family(), 16, "bold"),
            spacing3=8,
        )
        history.tag_configure("note", lmargin1=12, lmargin2=24, spacing3=4)
        for version, notes in UPDATE_HISTORY:
            history.insert("end", version + "\n", "version")
            for note in notes:
                history.insert("end", f"- {note}\n", "note")
            history.insert("end", "\n")
        history.configure(state="disabled")
        ThemedArtButton(
            center,
            text="Back to Main Menu",
            width=240,
            height=48,
            palette="selected",
            text_scale=0.5,
            command=self.show_main_menu,
        ).pack(pady=(4, 0))

    def show_setup(self) -> None:
        self._screen = "setup"
        self.clear()
        theme = _theme()
        tint = theme.screen_bg
        center = self._open_menu_panel(tint)

        self._menu_text(
            center,
            "GAME SETTINGS",
            tint,
            fg=theme.title_fg,
            size=32,
            bold=True,
        )
        self._menu_text(
            center,
            (
                "Choose Standard for solo or team battles, Survival Draft to "
                "auction cards with Jelly Beans, or Zombie Tower to "
                "survive against a growing horde."
            ),
            tint,
            fg=theme.body_fg,
            size=16,
            wraplength=720,
            pady=(12, 28),
        )

        form = self._wallpaper_frame(center, tint)
        form.pack()

        self.game_mode_var = tk.StringVar(value="Standard")
        self.standard_mode_var = tk.StringVar(value="Solo")
        ttk.Label(form, text="Game mode", style="SetupBody.TLabel").grid(
            row=0, column=0, sticky="e", pady=8, padx=8
        )
        game_mode = ttk.Combobox(
            form,
            textvariable=self.game_mode_var,
            values=["Standard", SURVIVAL_DRAFT_MODE, ZOMBIES_MODE],
            state="readonly",
            width=26,
            font=(_font_family(), 16),
            style="Setup.TCombobox",
        )
        game_mode.grid(row=0, column=1, sticky="w", padx=8)
        game_mode.bind("<<ComboboxSelected>>", self._on_game_mode_changed)

        self._standard_mode_label = ttk.Label(
            form, text="Standard play", style="SetupBody.TLabel"
        )
        self._standard_mode_label.grid(
            row=1, column=0, sticky="e", pady=8, padx=8
        )
        self._standard_mode_picker = ttk.Combobox(
            form,
            textvariable=self.standard_mode_var,
            values=["Solo", "Teams"],
            state="readonly",
            width=18,
            font=(_font_family(), 16),
            style="Setup.TCombobox",
        )
        self._standard_mode_picker.grid(row=1, column=1, sticky="w", padx=8)
        self._standard_mode_picker.bind(
            "<<ComboboxSelected>>", self._on_game_mode_changed
        )

        self.mode_var = tk.StringVar(value="1")
        ttk.Label(form, text="Match size", style="SetupBody.TLabel").grid(
            row=2, column=0, sticky="e", pady=8, padx=8
        )
        player_counts = ["1 — vs bot"] + [
            f"{count} players" for count in range(2, PLAYER_COUNT_MAX + 1)
        ]
        modes = ttk.Combobox(
            form,
            textvariable=self.mode_var,
            values=player_counts,
            state="readonly",
            width=18,
            font=(_font_family(), 16),
            style="Setup.TCombobox",
        )
        modes.current(0)
        modes.grid(row=2, column=1, sticky="w", padx=8)
        self._player_count_picker = modes

        self.hp_var = tk.StringVar(value=str(DEFAULT_STARTING_HP))
        hp_label = ttk.Label(form, text="Starting HP", style="SetupBody.TLabel")
        hp_label.grid(row=3, column=0, sticky="e", pady=8, padx=8)
        hp_entry = ttk.Entry(
            form,
            textvariable=self.hp_var,
            width=12,
            font=(_font_family(), 16),
            style="Setup.TEntry",
        )
        hp_entry.grid(row=3, column=1, sticky="w", padx=8)

        self.pp_var = tk.StringVar(value=str(DEFAULT_POWER_POINTS))
        pp_label = ttk.Label(form, text="Power points / card", style="SetupBody.TLabel")
        pp_label.grid(row=4, column=0, sticky="e", pady=8, padx=8)
        pp_entry = ttk.Entry(
            form,
            textvariable=self.pp_var,
            width=12,
            font=(_font_family(), 16),
            style="Setup.TEntry",
        )
        pp_entry.grid(row=4, column=1, sticky="w", padx=8)

        self.deck_size_var = tk.IntVar(value=DECK_SIZE)
        deck_size_label = ttk.Label(form, text="Max cards / deck", style="SetupBody.TLabel")
        deck_size_label.grid(row=5, column=0, sticky="e", pady=8, padx=8)
        deck_row = self._wallpaper_frame(form, tint)
        deck_row.grid(row=5, column=1, sticky="w", padx=8)
        ThemedArtButton(
            deck_row,
            text="-",
            width=42,
            height=38,
            palette="normal",
            command=self._deck_size_down,
        ).pack(side="left")
        self._deck_size_label = ttk.Label(
            deck_row,
            textvariable=self.deck_size_var,
            style="SetupBody.TLabel",
            width=4,
            anchor="center",
        )
        self._deck_size_label.pack(side="left", padx=8)
        ThemedArtButton(
            deck_row,
            text="+",
            width=42,
            height=38,
            palette="normal",
            command=self._deck_size_up,
        ).pack(side="left")

        self.game_log_var = tk.BooleanVar(value=self.enable_game_log)
        game_log_check = ttk.Checkbutton(
            form,
            text="Enable in-game log",
            variable=self.game_log_var,
            style="Lab.TCheckbutton",
        )
        game_log_check.grid(
            row=6, column=0, columnspan=2, sticky="w", padx=8, pady=(8, 0)
        )

        self.deck_inspector_var = tk.BooleanVar(value=self.show_deck_inspector)
        deck_inspector_check = ttk.Checkbutton(
            form,
            text="Show every player's deck and cooldowns in the game log",
            variable=self.deck_inspector_var,
            style="Lab.TCheckbutton",
        )
        deck_inspector_check.grid(
            row=7, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 8)
        )

        self._setup_rules_label = self._menu_text(
            center,
            self._setup_rules_text(DECK_SIZE),
            tint,
            fg=theme.body_fg,
            size=16,
            wraplength=720,
            pady=(24, 12),
        )
        self._setup_start_button = ThemedArtButton(
            center,
            text="Start Game",
            width=260,
            height=52,
            palette="selected",
            text_scale=0.5,
            command=self.begin_card_lab,
        )
        self._setup_start_button.pack(pady=8)
        self._on_game_mode_changed()

        online_row = tk.Frame(center, bg=tint)
        online_row.pack(pady=(6, 8))
        ThemedArtButton(
            online_row,
            text="Host Online",
            width=200,
            height=48,
            palette="steal",
            text_scale=0.55,
            command=self._host_online_game,
        ).pack(side="left", padx=6)
        ThemedArtButton(
            online_row,
            text="Host on Vercel",
            width=200,
            height=48,
            palette="heavy_hit",
            text_scale=0.55,
            command=self._host_vercel_game,
        ).pack(side="left", padx=6)
        join_row = tk.Frame(center, bg=tint)
        join_row.pack(pady=(0, 8))
        ThemedArtButton(
            join_row,
            text="Join Online by Code",
            width=220,
            height=48,
            palette="normal",
            text_scale=0.5,
            command=self._join_online_game,
        ).pack(side="left", padx=6)
        ThemedArtButton(
            join_row,
            text="Join LAN by Code",
            width=220,
            height=48,
            palette="selected",
            text_scale=0.5,
            command=self._join_lan_game,
        ).pack(side="left", padx=6)

        theme_row = self._wallpaper_frame(center, tint)
        theme_row.pack(pady=(16, 4))
        ttk.Label(theme_row, text="Theme", style="SetupBody.TLabel").pack(
            side="left", padx=(0, 8)
        )
        names = theme_names()
        current = theme.name if theme.name in names else names[0]
        self.theme_var = tk.StringVar(value=current)
        theme_pick = ttk.Combobox(
            theme_row,
            textvariable=self.theme_var,
            values=names,
            state="readonly",
            width=22,
            font=(_font_family(), 14),
            style="Setup.TCombobox",
        )
        theme_pick.pack(side="left", padx=4)
        theme_pick.bind("<<ComboboxSelected>>", self._on_pick_theme)
        ThemedArtButton(
            theme_row,
            text="Random",
            width=120,
            height=42,
            palette="normal",
            text_scale=0.5,
            command=self._on_random_theme,
        ).pack(side="left", padx=6)
        self._theme_label = self._menu_text(
            center,
            f"Theme: {theme.name} ({theme.card_style}) — {theme.font_family}",
            tint,
            fg=theme.body_fg,
            size=16,
            pady=(8, 0),
        )
        ThemedArtButton(
            center,
            text="Back to Main Menu",
            width=240,
            height=46,
            palette="normal",
            text_scale=0.5,
            command=self.show_main_menu,
        ).pack(pady=(8, 0))

    def _normalize_online_url(
        self,
        value: str,
        *,
        default_scheme: str,
    ) -> str | None:
        url = value.strip().rstrip("/")
        if "://" not in url:
            url = f"{default_scheme}://{url}"
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            messagebox.showerror(
                "Invalid Server URL",
                "Enter a server base address, such as http://192.168.1.20:54321.",
                parent=self,
            )
            return None
        return url

    def _online_server_url(self) -> str | None:
        config_path = Path.home() / ".crash_out_online_url"
        url = os.environ.get("CRASH_OUT_ONLINE_URL", "").strip()
        if not url:
            try:
                url = config_path.read_text(encoding="utf-8").strip()
            except OSError:
                pass
        if not url:
            url = simpledialog.askstring(
                "Online Multiplayer",
                "Enter the public Crash Out server URL (from the server deployment):",
                parent=self,
            )
            if not url:
                return None
        url = self._normalize_online_url(url, default_scheme="https")
        if not url:
            return None
        try:
            config_path.write_text(url, encoding="utf-8")
        except OSError:
            pass
        return url

    def _launch_online_window(self, url: str) -> None:
        if sys.platform == "darwin":
            if not webbrowser.open(url, new=1):
                messagebox.showerror(
                    "Online Multiplayer",
                    "Could not open the online game in your default browser.",
                    parent=self,
                )
            return
        try:
            import webview
        except ImportError:
            messagebox.showerror(
                "Online Multiplayer",
                "Install the windowed online dependencies with:\n"
                "python -m pip install -r requirements-windowed-online.txt",
                parent=self,
            )
            return
        self.withdraw()
        try:
            webview.create_window(
                "Crash Out Online",
                url,
                width=1100,
                height=820,
                min_size=(640, 520),
            )
            webview.start()
        except Exception as exc:
            messagebox.showerror("Online Multiplayer", str(exc), parent=self)
        finally:
            self.deiconify()

    def _host_online_game(self) -> None:
        server_url = self._online_server_url()
        if server_url:
            self._launch_online_window(server_url)

    def _host_vercel_game(self) -> None:
        self._launch_online_window(VERCEL_MULTIPLAYER_URL)

    def _join_online_game(self) -> None:
        server_url = self._online_server_url()
        if server_url:
            self._join_game_at_server(server_url, "Join Online Game")

    def _join_lan_game(self) -> None:
        address = simpledialog.askstring(
            "Join LAN Game",
            "Enter the host's LAN address (shown when they host):",
            parent=self,
        )
        if not address:
            return
        server_url = self._normalize_online_url(address, default_scheme="http")
        if server_url:
            self._join_game_at_server(server_url, "Join LAN Game")

    def _join_game_at_server(self, server_url: str, title: str) -> None:
        code = simpledialog.askstring(
            title,
            "Enter the six-digit room code:",
            parent=self,
        )
        if code is None:
            return
        code = code.strip()
        if not re.fullmatch(r"[0-9]{6}", code):
            messagebox.showerror(
                "Invalid Room Code",
                "Room codes contain exactly six digits.",
                parent=self,
            )
            return
        name = simpledialog.askstring(
            title,
            "Enter your player name:",
            initialvalue="Player",
            parent=self,
        )
        if name is None:
            return
        query = urlencode({"join": code, "name": name.strip() or "Player"})
        self._launch_online_window(f"{server_url}/?{query}")

    def _setup_rules_text(self, deck_size: int) -> str:
        last = deck_size
        lines = [
            f"Max HP = 2x starting. Last card ({last}) = Mercy "
            f"({FIFTH_CARD_HEAL} heal any target).",
            f"Deck size {DECK_SIZE_MIN}-{DECK_SIZE_MAX}.",
        ]
        if allows_duplicate_archetypes(deck_size):
            lines.append(
                "12+ cards: duplicate types allowed "
                "(Steal / Heavy Hit / Shield / Poison still one each)."
            )
        else:
            lines.append(
                "Under 12 cards: each type is unique "
                "(duplicates unlock at 12+). Names change every 10% damage."
            )
        return "\n".join(lines)

    def _refresh_setup_rules(self) -> None:
        if getattr(self, "_setup_rules_label", None) is None:
            return
        try:
            if not self._setup_rules_label.winfo_exists():
                return
        except tk.TclError:
            return
        self._on_game_mode_changed()

    def _deck_size_up(self) -> None:
        value = clamp_deck_size(int(self.deck_size_var.get()) + 1)
        self.deck_size_var.set(value)
        self._refresh_setup_rules()

    def _deck_size_down(self) -> None:
        value = clamp_deck_size(int(self.deck_size_var.get()) - 1)
        self.deck_size_var.set(value)
        self._refresh_setup_rules()

    def _on_game_mode_changed(self, _event: tk.Event | None = None) -> None:
        self.game_mode = self.game_mode_var.get()
        standard = self.game_mode == "Standard"
        teams = standard and self.standard_mode_var.get() == "Teams"
        self.team_mode = teams
        zombies = self.game_mode == ZOMBIES_MODE
        survival_draft = self.game_mode == SURVIVAL_DRAFT_MODE
        if standard and not teams:
            player_counts = ["1 — vs bot"] + [
                f"{count} players" for count in range(2, PLAYER_COUNT_MAX + 1)
            ]
        elif zombies:
            player_counts = ["1 player"] + [
                f"{count} players" for count in range(2, PLAYER_COUNT_MAX + 1)
            ]
        else:
            player_counts = [
                f"{count} players" for count in range(2, PLAYER_COUNT_MAX + 1)
            ]
        self._player_count_picker.configure(values=player_counts)
        if self.mode_var.get() not in player_counts:
            self.mode_var.set(player_counts[0])
        if standard:
            self._standard_mode_label.grid()
            self._standard_mode_picker.grid()
        else:
            self._standard_mode_label.grid_remove()
            self._standard_mode_picker.grid_remove()
        setup_options = (
            self._setup_rules_text(int(self.deck_size_var.get()))
            if standard
            else (
                "Survival Draft: new player names start with 500 Jelly Beans. "
                "Bid in 1-bean increments; passing withdraws from that card. "
                "Complete a deck with one free Mercy card, then battle for "
                "50 beans per kill and 100 for a win. Trades exchange one card "
                "for one card and require both players to accept."
                if survival_draft
                else (
                    "Zombie Tower: floor N has N Zombies. Zombies gain 50 HP "
                    "and 10 attack damage per floor. Survivors gain 50 max HP and "
                    "heal 100 when starting each new floor. Random roles: Rogue "
                    "deals 2x damage, Tank takes half damage, Assassin starts with "
                    "2x HP, and Mage gets 2 extra unique cards. Roles do not "
                    "repeat until all four have been used."
                )
            )
        )
        if teams:
            setup_options = (
                "Teams: after each deck, enter a team name and then a player "
                "name. Players entering the same team name join that team. "
                "Choose at least 2 players. Share healing with teammates; "
                "damage and marks are ignored."
            )
        self._set_menu_text(
            self._setup_rules_label,
            setup_options,
            wraplength=720,
        )
        self._setup_start_button.set_text(
            "Continue to Auction"
            if survival_draft
            else "Continue to Card Lab"
        )

    def begin_card_lab(self) -> None:
        try:
            hp = int(self.hp_var.get().strip())
            pp = int(self.pp_var.get().strip())
            deck_size = int(self.deck_size_var.get())
        except ValueError:
            play_sfx(SFX_DENY)
            messagebox.showerror(
                "Invalid input", "HP, power points, and max cards must be numbers."
            )
            return
        if not (HP_MIN <= hp <= HP_MAX):
            play_sfx(SFX_DENY)
            messagebox.showerror("Invalid HP", f"Starting HP must be {HP_MIN}-{HP_MAX}.")
            return
        if not (PP_MIN <= pp <= PP_MAX):
            play_sfx(SFX_DENY)
            messagebox.showerror(
                "Invalid PP", f"Power points must be {PP_MIN}-{PP_MAX}."
            )
            return
        if not (DECK_SIZE_MIN <= deck_size <= DECK_SIZE_MAX):
            play_sfx(SFX_DENY)
            messagebox.showerror(
                "Invalid deck size",
                f"Max cards must be {DECK_SIZE_MIN}-{DECK_SIZE_MAX}.",
            )
            return

        play_sfx(SFX_UI_CLICK)
        mode = self.mode_var.get()
        try:
            count = int(mode.split()[0])
        except (ValueError, IndexError):
            play_sfx(SFX_DENY)
            messagebox.showerror(
                "Invalid match size",
                "Enter a whole number of players.",
                parent=self,
            )
            return
        selected_mode = self.game_mode_var.get()
        teams_mode = (
            selected_mode == "Standard"
            and self.standard_mode_var.get() == "Teams"
        )
        survival_draft = selected_mode == SURVIVAL_DRAFT_MODE
        if ((teams_mode or survival_draft) and count < 2) or (
            not (teams_mode or survival_draft)
            and not 1 <= count <= PLAYER_COUNT_MAX
        ):
            play_sfx(SFX_DENY)
            messagebox.showerror(
                "Invalid match size",
                (
                    "Teams and Survival Draft require at least 2 players."
                    if teams_mode or survival_draft
                    else f"Choose between 1 and {PLAYER_COUNT_MAX} players."
                ),
                parent=self,
            )
            return
        self.settings = MatchSettings(count, hp, pp, deck_size)
        self.game_mode = selected_mode
        self.team_mode = teams_mode
        self.enable_game_log = bool(self.game_log_var.get())
        self.show_deck_inspector = bool(self.deck_inspector_var.get())
        self.starting_hp = hp
        self.crafted = []
        self.all_player_decks = []
        self._randomized_bot_deck = None
        self.player_names = []
        self.team_assignments = []
        self.team_display_names = {}
        self._survival_balances = {}
        self._survival_offer_card = None
        self._survival_kill_awarded = set()
        self._survival_match_awarded = False
        self._survival_trade_offer = None
        self.crafting_player = 1
        self.craft_slot = 1
        if survival_draft:
            self._collect_survival_draft_names(1)
        else:
            self.show_craft()

    def _collect_survival_draft_names(self, player_number: int) -> None:
        assert self.settings is not None
        if player_number > self.settings.player_count:
            self._start_survival_draft()
            return
        self._ask_player_name(
            player_number,
            lambda: self._collect_survival_draft_names(player_number + 1),
        )

    def _start_survival_draft(self) -> None:
        assert self.settings is not None
        try:
            balances = {
                name.casefold(): self._survival_store.get_or_create_balance(name)
                for name in self.player_names
            }
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror(
                "Jelly Bean Save Error",
                f"Could not load player balances:\n{exc}",
                parent=self,
            )
            self.show_setup()
            return

        self._survival_balances = balances
        self._survival_cards_to_buy = self.settings.deck_size - 1
        self.players = [
            Player(
                name=name,
                hp=self.settings.starting_hp,
                max_hp=self.settings.starting_hp * 2,
                jelly_beans=balances[name.casefold()],
            )
            for name in self.player_names
        ]
        self._zombie_human_count = len(self.players)
        self._match_kills = [0 for _ in self.players]
        self._match_damage = [0 for _ in self.players]
        self._game_log = ["Survival Draft auction begins."]
        self._start_survival_auction_lot()

    def _survival_cards_remaining(self, player_idx: int) -> int:
        return max(
            0,
            self._survival_cards_to_buy - len(self.players[player_idx].hand),
        )

    def _survival_max_bid(self, player_idx: int) -> int:
        player = self.players[player_idx]
        remaining_after_this_card = max(
            0, self._survival_cards_remaining(player_idx) - 1
        )
        return (player.jelly_beans or 0) - remaining_after_this_card

    def _start_survival_auction_lot(self) -> None:
        self._create_survival_auction_lot()
        self._show_survival_auction()

    def _create_survival_auction_lot(self) -> None:
        assert self.settings is not None
        cards = self._make_random_crafted_deck(
            self.settings.power_points,
            vs_bot=False,
            deck_size=self.settings.deck_size,
        )
        self._survival_offer_card = copy.deepcopy(random.choice(cards))
        self._survival_high_bid = 0
        self._survival_high_bidder = None
        self._survival_bid_candidates = {
            index
            for index in range(len(self.players))
            if self._survival_cards_remaining(index) > 0
        }
        self._survival_passed = set()
        self._survival_last_bidder = -1
        self._survival_current_bidder = None

    def _next_survival_bidder(self) -> int | None:
        if not self.players:
            return None
        minimum_bid = self._survival_high_bid + 1
        for offset in range(1, len(self.players) + 1):
            player_idx = (self._survival_last_bidder + offset) % len(self.players)
            if (
                player_idx not in self._survival_bid_candidates
                or player_idx == self._survival_high_bidder
            ):
                continue
            if self._survival_max_bid(player_idx) < minimum_bid:
                self._survival_bid_candidates.discard(player_idx)
                self._survival_passed.add(player_idx)
                self.append_log(
                    f"{self.players[player_idx].name} cannot afford the minimum "
                    "bid while saving for remaining cards, so they pass."
                )
                continue
            return player_idx
        return None

    def _resolve_survival_auction_lot(self) -> bool:
        if self._survival_high_bidder is None:
            if all(
                self._survival_max_bid(index) < 1
                for index in range(len(self.players))
                if self._survival_cards_remaining(index) > 0
            ):
                messagebox.showerror(
                    "Insufficient Jelly Beans",
                    "Every remaining player needs more Jelly Beans to finish "
                    "their deck.",
                    parent=self,
                )
                self.show_setup()
                return False
            self.append_log("Everyone passed; the card is discarded.")
            return True

        winner_idx = self._survival_high_bidder
        winner = self.players[winner_idx]
        try:
            new_balance = self._survival_store.adjust_balance(
                winner.name, -self._survival_high_bid
            )
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror(
                "Jelly Bean Save Error",
                f"Could not save this card purchase:\n{exc}",
                parent=self,
            )
            self.show_setup()
            return False

        assert self._survival_offer_card is not None
        card = copy.deepcopy(self._survival_offer_card)
        card.id = len(winner.hand) + 1
        card.cooldown_remaining = 0
        winner.hand.append(card)
        winner.jelly_beans = new_balance
        self._survival_balances[winner.name.casefold()] = new_balance
        self.append_log(
            f"{winner.name} wins {card.name} for {self._survival_high_bid} "
            f"Jelly Beans."
        )
        return True

    def _show_survival_auction(self) -> None:
        while True:
            if all(
                self._survival_cards_remaining(index) == 0
                for index in range(len(self.players))
            ):
                self._finish_survival_draft()
                return

            if self._survival_offer_card is None:
                self._create_survival_auction_lot()

            player_idx = self._next_survival_bidder()
            if player_idx is None:
                if not self._resolve_survival_auction_lot():
                    return
                self._create_survival_auction_lot()
                continue

            self._survival_current_bidder = player_idx
            self._render_survival_auction()
            return

    def _render_survival_auction(self) -> None:
        assert self._survival_offer_card is not None
        assert self._survival_current_bidder is not None
        theme = _theme()
        self._screen = "survival_auction"
        self.clear()
        center = self._open_menu_panel(theme.screen_bg)
        bidder = self.players[self._survival_current_bidder]
        card = self._survival_offer_card
        self._menu_text(
            center,
            "SURVIVAL DRAFT AUCTION",
            theme.screen_bg,
            fg=theme.title_fg,
            size=30,
            bold=True,
        )
        self._menu_text(
            center,
            (
                f"Current bidder: {bidder.name} — "
                f"{bidder.jelly_beans} Jelly Beans"
            ),
            theme.screen_bg,
            fg=theme.body_fg,
            size=18,
            pady=(12, 8),
        )
        card_frame = tk.Frame(
            center,
            bg=theme.panel_bg,
            highlightbackground=theme.panel_border,
            highlightthickness=3,
            padx=28,
            pady=20,
        )
        card_frame.pack(pady=8)
        tk.Label(
            card_frame,
            text=card.name,
            bg=theme.panel_bg,
            fg=theme.title_fg,
            font=(_font_family(), 24, "bold"),
        ).pack()
        tk.Label(
            card_frame,
            text=f"{card.damage} damage  |  {card.heal} healing",
            bg=theme.panel_bg,
            fg=theme.body_fg,
            font=(_font_family(), 16),
        ).pack(pady=(8, 0))
        high_bid_text = (
            "No bids yet."
            if self._survival_high_bidder is None
            else (
                f"High bid: {self._survival_high_bid} Jelly Beans by "
                f"{self.players[self._survival_high_bidder].name}"
            )
        )
        self._menu_text(
            center,
            high_bid_text,
            theme.screen_bg,
            fg=theme.body_fg,
            size=16,
            pady=(8, 6),
        )
        minimum_bid = self._survival_high_bid + 1
        maximum_bid = self._survival_max_bid(self._survival_current_bidder)
        self._menu_text(
            center,
            f"Your bid must be {minimum_bid}–{maximum_bid}. Passing withdraws you "
            "from this card only.",
            theme.screen_bg,
            fg=theme.body_fg,
            size=14,
            pady=(4, 8),
        )
        bid_row = tk.Frame(center, bg=theme.screen_bg)
        bid_row.pack()
        self._survival_bid_var = tk.StringVar(value=str(minimum_bid))
        ttk.Entry(
            bid_row,
            textvariable=self._survival_bid_var,
            width=10,
            font=(_font_family(), 16),
            style="Setup.TEntry",
        ).pack(side="left", padx=8)
        ThemedArtButton(
            bid_row,
            text="Bid",
            width=130,
            height=44,
            palette="selected",
            command=self._submit_survival_bid,
        ).pack(side="left", padx=8)
        ThemedArtButton(
            bid_row,
            text="Pass",
            width=130,
            height=44,
            palette="normal",
            command=self._pass_survival_bid,
        ).pack(side="left", padx=8)

    def _submit_survival_bid(self) -> None:
        player_idx = self._survival_current_bidder
        if player_idx is None:
            return
        try:
            amount = int(self._survival_bid_var.get().strip())
        except ValueError:
            messagebox.showerror(
                "Invalid bid", "Enter a whole number of Jelly Beans.", parent=self
            )
            return
        minimum_bid = self._survival_high_bid + 1
        maximum_bid = self._survival_max_bid(player_idx)
        if not minimum_bid <= amount <= maximum_bid:
            messagebox.showerror(
                "Invalid bid",
                f"Your bid must be between {minimum_bid} and {maximum_bid}.",
                parent=self,
            )
            return
        self._survival_high_bid = amount
        self._survival_high_bidder = player_idx
        self._survival_last_bidder = player_idx
        self.append_log(
            f"{self.players[player_idx].name} bids {amount} Jelly Beans."
        )
        self._show_survival_auction()

    def _pass_survival_bid(self) -> None:
        player_idx = self._survival_current_bidder
        if player_idx is None:
            return
        self._survival_bid_candidates.discard(player_idx)
        self._survival_passed.add(player_idx)
        self._survival_last_bidder = player_idx
        self.append_log(f"{self.players[player_idx].name} passes on the card.")
        self._show_survival_auction()

    def _finish_survival_draft(self) -> None:
        assert self.settings is not None
        for player in self.players:
            player.hand.append(make_mercy_card(self.settings.deck_size, player.hand))
        self._survival_offer_card = None
        self._game_log.append("All decks are complete. The battle begins.")
        self.start_match()

    def show_craft(self) -> None:
        self._screen = "craft"
        assert self.settings is not None
        self.clear()
        deck_size = self.settings.deck_size
        if self.craft_slot >= deck_size:
            if not any(card.heal_any for card in self.crafted):
                self.crafted.append(make_mercy_card(deck_size, self.crafted))
                play_sfx(SFX_MERCY_ADD)
            self._show_crafted_deck_complete()
            return

        pp = self.settings.power_points
        craftable_size = max(1, deck_size - 1)
        if self.settings.vs_bot:
            lab_title = f"Card Lab — Card {self.craft_slot}/{craftable_size}"
            lab_hint = (
                f"Spend exactly {pp} power points (damage + heal)."
            )
        else:
            lab_title = (
                f"Card Lab — player-{self.crafting_player} "
                f"— Card {self.craft_slot}/{craftable_size}"
            )
            lab_hint = (
                f"player-{self.crafting_player}, spend exactly {pp} power points "
                f"(damage + heal). Craftable cards are shuffled and re-dealt when "
                f"everyone is done. Mercy and unique-effect cards stay with their owner."
            )
        theme = _theme()
        tint = theme.screen_bg
        lab = self._open_menu_panel(tint)
        self._menu_text(
            lab,
            lab_title,
            tint,
            fg=theme.title_fg,
            size=32,
            bold=True,
        )
        ThemedArtButton(
            lab,
            "Reset Game",
            command=self._reset_game,
            width=180,
            height=44,
            palette="heavy_hit",
        ).pack(pady=(8, 4))
        deck_io = self._wallpaper_frame(lab, tint)
        deck_io.pack(pady=(0, 6))
        ThemedArtButton(
            deck_io,
            "Import Deck",
            command=self._import_deck,
            width=160,
            height=40,
            palette="normal",
        ).pack(side="left", padx=6)
        ThemedArtButton(
            deck_io,
            "Random Deck",
            command=self._randomize_crafted_deck,
            width=220,
            height=40,
            palette="heavy_hit",
            text_scale=0.8,
        ).pack(side="left", padx=6)
        if self.crafting_player == 1:
            ThemedArtButton(
                deck_io,
                "Random All",
                command=self._randomize_all_decks,
                width=150,
                height=40,
                palette="selected",
            ).pack(side="left", padx=6)
        type_hint = (
            f"Duplicate types allowed (deck 12+); "
            f"uniques still one each; max {MAX_UNIQUE_CARDS_IN_DECK} unique cards in a 10-card deck."
            if self.settings.allow_duplicate_archetypes
            else f"No duplicate types (names change every 10% damage); max {MAX_UNIQUE_CARDS_IN_DECK} unique cards in a 10-card deck."
        )
        self._menu_text(
            lab,
            f"{lab_hint} {type_hint}",
            tint,
            fg=theme.body_fg,
            size=16,
            wraplength=800,
            pady=(8, 12),
        )

        if self.crafted:
            self._menu_text(
                lab,
                "Deck so far — click a card to remove it:",
                tint,
                fg=theme.body_fg,
                size=16,
                pady=(0, 4),
            )
            deck_row = self._wallpaper_frame(lab, tint)
            deck_width = max(320, min(880, self.container.winfo_width() - 64))
            deck_row.configure(width=deck_width)
            deck_row.pack(pady=(0, 8))
            deck_row.grid_propagate(False)
            columns = max(1, min(8, (deck_width + 12) // (DECK_MINI_W + 12)))
            rows = (len(self.crafted) + columns - 1) // columns
            deck_row.configure(
                height=rows * int(DECK_MINI_W * CARD_ASPECT) + rows * 8
            )
            for column in range(columns):
                deck_row.grid_columnconfigure(column, weight=1)
            for index, card in enumerate(self.crafted):
                face = RoundedCardButton(
                    deck_row,
                    card,
                    command=lambda card_index=index: self._remove_crafted_card(
                        card_index
                    ),
                    width=DECK_MINI_W,
                )
                face.grid(
                    row=index // columns,
                    column=index % columns,
                    padx=6,
                    pady=4,
                )

        self.steal_var = tk.BooleanVar(value=False)
        self.heavy_hit_var = tk.BooleanVar(value=False)
        self.shield_var = tk.BooleanVar(value=False)
        self.poison_var = tk.BooleanVar(value=False)
        self.lava_var = tk.BooleanVar(value=False)
        self.reaper_var = tk.BooleanVar(value=False)
        self.vampire_var = tk.BooleanVar(value=False)
        self.cure_var = tk.BooleanVar(value=False)
        self.freeze_var = tk.BooleanVar(value=False)
        self.gamble_var = tk.BooleanVar(value=False)
        self.lullaby_var = tk.BooleanVar(value=False)
        self.smoke_var = tk.BooleanVar(value=False)
        self._shield_pick = None

        unique_row = self._wallpaper_frame(lab, tint)
        unique_row.pack(pady=(0, 10))
        any_unique = False

        if can_add_steal_card(self.crafted, pp) and not self.settings.vs_bot:
            UniquePickCard(
                unique_row,
                "Steal",
                variable=self.steal_var,
                command=self._on_steal_toggle,
                palette="steal",
                bg=tint,
            ).pack(side="left", padx=8)
            any_unique = True
        elif deck_has_steal(self.crafted):
            UniquePickCard(
                unique_row,
                "Steal",
                variable=tk.BooleanVar(value=True),
                palette="disabled",
                bg=tint,
                locked=True,
            ).pack(side="left", padx=8)
            any_unique = True

        if can_add_heavy_hit_card(self.crafted):
            UniquePickCard(
                unique_row,
                "Heavy Hit",
                variable=self.heavy_hit_var,
                command=self._on_heavy_hit_toggle,
                palette="heavy_hit",
                bg=tint,
            ).pack(side="left", padx=8)
            any_unique = True
        elif deck_has_heavy_hit(self.crafted):
            UniquePickCard(
                unique_row,
                "Heavy Hit",
                variable=tk.BooleanVar(value=True),
                palette="disabled",
                bg=tint,
                locked=True,
            ).pack(side="left", padx=8)
            any_unique = True

        if can_add_shield_card(self.crafted, pp):
            self._shield_pick = UniquePickCard(
                unique_row,
                "Shield",
                variable=self.shield_var,
                command=self._on_shield_toggle,
                palette="selected",
                bg=tint,
            )
            self._shield_pick.pack(side="left", padx=8)
            any_unique = True
        elif deck_has_shield(self.crafted):
            self._shield_pick = None
            UniquePickCard(
                unique_row,
                "Shield",
                variable=tk.BooleanVar(value=True),
                palette="disabled",
                bg=tint,
                locked=True,
            ).pack(side="left", padx=8)
            any_unique = True
        else:
            self._shield_pick = None

        if can_add_poison_card(self.crafted):
            UniquePickCard(
                unique_row,
                "Poison",
                variable=self.poison_var,
                command=self._on_poison_toggle,
                palette="poison",
                bg=tint,
            ).pack(side="left", padx=8)
            any_unique = True
        elif deck_has_poison(self.crafted):
            UniquePickCard(
                unique_row,
                "Poison",
                variable=tk.BooleanVar(value=True),
                palette="disabled",
                bg=tint,
                locked=True,
            ).pack(side="left", padx=8)
            any_unique = True

        if can_add_vampire_card(self.crafted):
            UniquePickCard(
                unique_row,
                "Vampire",
                variable=self.vampire_var,
                command=self._on_vampire_toggle,
                palette="poison",
                bg=tint,
            ).pack(side="left", padx=8)
            any_unique = True
        else:
            UniquePickCard(
                unique_row,
                "Vampire",
                variable=tk.BooleanVar(value=True),
                palette="disabled",
                bg=tint,
                locked=True,
            ).pack(side="left", padx=8)
            any_unique = True
        UniquePickCard(
            unique_row,
            "Floor is Lava",
            variable=self.lava_var,
            command=self._on_lava_toggle,
            palette="selected",
            bg=tint,
        ).pack(side="left", padx=8)
        any_unique = True
        UniquePickCard(
            unique_row,
            "Reaper",
            variable=self.reaper_var,
            command=self._on_reaper_toggle,
            palette="selected",
            bg=tint,
        ).pack(side="left", padx=8)
        any_unique = True
        UniquePickCard(
            unique_row,
            "Cure",
            variable=self.cure_var,
            command=self._on_cure_toggle,
            palette="selected",
            bg=tint,
        ).pack(side="left", padx=8)
        any_unique = True
        UniquePickCard(
            unique_row,
            "Freeze",
            variable=self.freeze_var,
            command=self._on_freeze_toggle,
            palette="selected",
            bg=tint,
        ).pack(side="left", padx=8)
        any_unique = True
        UniquePickCard(
            unique_row,
            "Gamble",
            variable=self.gamble_var,
            command=self._on_gamble_toggle,
            palette="selected",
            bg=tint,
        ).pack(side="left", padx=8)
        any_unique = True
        if not any(card.lullaby for card in self.crafted):
            UniquePickCard(
                unique_row,
                "Lullaby",
                variable=self.lullaby_var,
                command=self._on_lullaby_toggle,
                palette="selected",
                bg=tint,
            ).pack(side="left", padx=8)
        else:
            UniquePickCard(
                unique_row,
                "Lullaby",
                variable=tk.BooleanVar(value=True),
                palette="disabled",
                bg=tint,
                locked=True,
            ).pack(side="left", padx=8)
        any_unique = True

        if not any(card.smoke for card in self.crafted):
            UniquePickCard(
                unique_row,
                "Smoke",
                variable=self.smoke_var,
                command=self._on_smoke_toggle,
                palette="selected",
                bg=tint,
            ).pack(side="left", padx=8)
        else:
            UniquePickCard(
                unique_row,
                "Smoke",
                variable=tk.BooleanVar(value=True),
                palette="disabled",
                bg=tint,
                locked=True,
            ).pack(side="left", padx=8)
        any_unique = True

        if not any_unique:
            unique_row.pack_forget()

        budget = stat_budget(
            pp, self.steal_var.get(), shields=self.shield_var.get()
        )
        self.damage_var = tk.IntVar(value=budget // 2 if budget else 0)
        row = self._wallpaper_frame(lab, tint)
        row.pack(pady=8)
        ttk.Label(row, text="Damage points", style="SetupBody.TLabel").pack(side="left")
        self._craft_scale = ttk.Scale(
            row,
            from_=0,
            to=max(0, budget),
            orient="horizontal",
            length=480,
            style="Green.Horizontal.TScale",
            command=self._on_damage_slide,
        )
        self._craft_scale.pack(side="left", padx=12)

        preview_row = self._wallpaper_frame(lab, tint)
        preview_row.pack(pady=12)
        placeholder = Card(self.craft_slot, "Allrounder", 0, 0)
        self.preview = RoundedCardButton(
            preview_row,
            placeholder,
            command=self.save_crafted_card,
            width=PREVIEW_CARD_W,
        )
        self.preview.pack()
        self.preview_status = ttk.Label(
            lab, text="Click the card to save it.", style="SetupBody.TLabel"
        )
        self.preview_status.pack(pady=(8, 0))

        if budget:
            self._craft_scale.set(budget // 2)
        else:
            self._on_damage_slide("0")

    def _show_crafted_deck_complete(self) -> None:
        assert self.settings is not None
        self._screen = "deck_complete"
        self.clear()
        theme = _theme()
        tint = theme.screen_bg
        panel = self._open_menu_panel(tint)
        self._menu_text(
            panel,
            "Deck Complete",
            tint,
            fg=theme.title_fg,
            size=32,
            bold=True,
        )
        self._menu_text(
            panel,
            f"Your full {len(self.crafted)}-card deck, including Mercy, is ready.",
            tint,
            fg=theme.body_fg,
            size=16,
            pady=(12, 20),
        )
        ThemedArtButton(
            self._ui,
            "Export Deck",
            command=self._export_deck,
            width=160,
            height=44,
            palette="selected",
        ).place(relx=1.0, x=-24, y=18, anchor="ne")
        ThemedArtButton(
            panel,
            "Continue to Match" if self.settings.vs_bot else "Continue",
            command=self._continue_after_deck_complete,
            width=220,
            height=48,
            palette="normal",
        ).pack(pady=8)

    def _continue_after_deck_complete(self) -> None:
        assert self.settings is not None
        if self.settings.vs_bot:
            self._ask_player_name(1, self.start_match)
        else:
            self._finish_player_craft()

    def _remove_crafted_card(self, card_index: int) -> None:
        if not 0 <= card_index < len(self.crafted):
            return
        self.crafted.pop(card_index)
        for slot, card in enumerate(self.crafted, start=1):
            card.id = slot
        self.craft_slot = len(self.crafted) + 1
        self._craft_scale = None
        play_sfx(SFX_UI_CLICK)
        self.show_craft()

    def _craft_budget(self) -> int:
        assert self.settings is not None
        if (
            self.lava_var.get()
            or self.reaper_var.get()
            or self.cure_var.get()
            or self.freeze_var.get()
            or self.gamble_var.get()
            or self.lullaby_var.get()
            or self.smoke_var.get()
        ):
            return 0
        return stat_budget(
            self.settings.power_points,
            self.steal_var.get(),
            shields=self.shield_var.get(),
        )

    def _on_steal_toggle(self) -> None:
        if self.steal_var.get():
            self.heavy_hit_var.set(False)
            self.shield_var.set(False)
            self.poison_var.set(False)
            self.lava_var.set(False)
            self.reaper_var.set(False)
            self.vampire_var.set(False)
            self.cure_var.set(False)
        self._refresh_craft_slider()

    def _on_heavy_hit_toggle(self) -> None:
        if self.heavy_hit_var.get():
            self.steal_var.set(False)
            self.shield_var.set(False)
            self.poison_var.set(False)
            self.lava_var.set(False)
            self.reaper_var.set(False)
            self.vampire_var.set(False)
            self.cure_var.set(False)
        self._refresh_craft_slider()

    def _on_shield_toggle(self) -> None:
        if self.shield_var.get():
            self.steal_var.set(False)
            self.heavy_hit_var.set(False)
            self.poison_var.set(False)
            self.lava_var.set(False)
            self.reaper_var.set(False)
            self.vampire_var.set(False)
            self.cure_var.set(False)
            # Shield cards have no damage or healing stats.
            self.damage_var.set(0)
            if self._craft_scale is not None:
                self._craft_scale.set(0)
        self._refresh_craft_slider()

    def _on_poison_toggle(self) -> None:
        if self.poison_var.get():
            self.steal_var.set(False)
            self.heavy_hit_var.set(False)
            self.shield_var.set(False)
            self.lava_var.set(False)
            self.reaper_var.set(False)
            self.vampire_var.set(False)
            self.cure_var.set(False)
            # Poison is damage-only — snap to full damage.
            budget = self._craft_budget()
            self.damage_var.set(budget)
            if self._craft_scale is not None:
                self._craft_scale.set(budget)
        self._refresh_craft_slider()

    def _on_lava_toggle(self) -> None:
        if self.lava_var.get():
            self.steal_var.set(False)
            self.heavy_hit_var.set(False)
            self.shield_var.set(False)
            self.poison_var.set(False)
            self.reaper_var.set(False)
            self.vampire_var.set(False)
            self.cure_var.set(False)
        self._refresh_craft_slider()

    def _on_reaper_toggle(self) -> None:
        if self.reaper_var.get():
            self.steal_var.set(False)
            self.heavy_hit_var.set(False)
            self.shield_var.set(False)
            self.poison_var.set(False)
            self.lava_var.set(False)
            self.vampire_var.set(False)
            self.cure_var.set(False)
        self._refresh_craft_slider()

    def _on_cure_toggle(self) -> None:
        if self.cure_var.get():
            self.steal_var.set(False)
            self.heavy_hit_var.set(False)
            self.shield_var.set(False)
            self.poison_var.set(False)
            self.lava_var.set(False)
            self.reaper_var.set(False)
            self.vampire_var.set(False)
        self._refresh_craft_slider()

    def _on_freeze_toggle(self) -> None:
        if self.freeze_var.get():
            for variable in (
                self.steal_var,
                self.heavy_hit_var,
                self.shield_var,
                self.poison_var,
                self.lava_var,
                self.reaper_var,
                self.vampire_var,
                self.cure_var,
                self.gamble_var,
                self.lullaby_var,
                self.smoke_var,
            ):
                variable.set(False)
        self._refresh_craft_slider()

    def _on_gamble_toggle(self) -> None:
        if self.gamble_var.get():
            for variable in (
                self.steal_var,
                self.heavy_hit_var,
                self.shield_var,
                self.poison_var,
                self.lava_var,
                self.reaper_var,
                self.vampire_var,
                self.cure_var,
                self.freeze_var,
                self.lullaby_var,
                self.smoke_var,
            ):
                variable.set(False)
        self._refresh_craft_slider()

    def _on_lullaby_toggle(self) -> None:
        if self.lullaby_var.get():
            for variable in (
                self.steal_var,
                self.heavy_hit_var,
                self.shield_var,
                self.poison_var,
                self.lava_var,
                self.reaper_var,
                self.vampire_var,
                self.cure_var,
                self.freeze_var,
                self.gamble_var,
                self.smoke_var,
            ):
                variable.set(False)
        self._refresh_craft_slider()

    def _on_smoke_toggle(self) -> None:
        if self.smoke_var.get():
            for variable in (
                self.steal_var,
                self.heavy_hit_var,
                self.shield_var,
                self.poison_var,
                self.lava_var,
                self.reaper_var,
                self.vampire_var,
                self.cure_var,
                self.freeze_var,
                self.gamble_var,
                self.lullaby_var,
            ):
                variable.set(False)
        self._refresh_craft_slider()

    def _on_vampire_toggle(self) -> None:
        if self.vampire_var.get():
            self.steal_var.set(False)
            self.heavy_hit_var.set(False)
            self.shield_var.set(False)
            self.poison_var.set(False)
            self.lava_var.set(False)
            self.reaper_var.set(False)
            self.cure_var.set(False)
        self._refresh_craft_slider()

    def _refresh_craft_slider(self) -> None:
        if self._craft_scale is None:
            return
        if any(
            variable.get()
            for variable in (
                self.steal_var,
                self.heavy_hit_var,
                self.shield_var,
                self.poison_var,
                self.lava_var,
                self.reaper_var,
                self.vampire_var,
                self.cure_var,
            )
        ):
            self.freeze_var.set(False)
            self.gamble_var.set(False)
            self.lullaby_var.set(False)
            self.smoke_var.set(False)
        budget = self._craft_budget()
        self._craft_scale.configure(to=max(0, budget))
        damage = min(self.damage_var.get(), budget)
        if self.shield_var.get():
            damage = 0
        elif self.poison_var.get():
            damage = budget
        elif self.lava_var.get():
            damage = 0
        elif (
            self.reaper_var.get()
            or self.cure_var.get()
            or self.freeze_var.get()
            or self.gamble_var.get()
            or self.lullaby_var.get()
            or self.smoke_var.get()
        ):
            damage = 0
        self.damage_var.set(damage)
        if budget:
            self._craft_scale.set(damage)
        self._on_damage_slide(str(damage))

    def _on_damage_slide(self, value: str) -> None:
        assert self.settings is not None
        preview_ok = self.preview is not None and self.preview.winfo_exists()
        status_ok = (
            self.preview_status is not None and self.preview_status.winfo_exists()
        )
        if not preview_ok or not status_ok:
            return
        budget = self._craft_budget()
        damage = int(float(value))
        damage = max(0, min(budget, damage))
        if self.shield_var.get() and damage > 0:
            self.shield_var.set(False)
        if self.poison_var.get() and damage < budget:
            self.poison_var.set(False)
        lava = self.lava_var.get()
        reaper = self.reaper_var.get()
        vampire = self.vampire_var.get()
        cure = self.cure_var.get()
        freeze = self.freeze_var.get()
        gamble = self.gamble_var.get()
        lullaby = self.lullaby_var.get()
        smoke = self.smoke_var.get()
        shields = self.shield_var.get()
        heal = 0 if shields else budget - damage
        self.damage_var.set(damage)
        archetype = name_for_split(damage, heal, budget if budget else 1)
        heavy_hit = self.heavy_hit_var.get()
        steals = self.steal_var.get()
        poisons = self.poison_var.get()
        if heavy_hit:
            name = "Heavy Hit"
        elif shields:
            name = "Shield"
        elif poisons:
            name = "Poison"
        elif lava:
            name = "Floor is Lava"
        elif reaper:
            name = "Reaper"
        elif vampire:
            name = "Vampire"
        elif cure:
            name = "Cure"
        elif freeze:
            name = "Freeze"
        elif gamble:
            name = "Gamble"
        elif lullaby:
            name = "Lullaby"
        elif smoke:
            name = "Smoke"
        else:
            name = archetype
        card = Card(
            id=self.craft_slot,
            name=name,
            damage=damage,
            heal=heal,
            steals=steals,
            heavy_hit=heavy_hit,
            shields=shields,
            poisons=poisons,
            lava=lava,
            reaper=reaper,
            vampire=vampire,
            cure=cure,
            freeze=freeze,
            gamble=gamble,
            lullaby=lullaby,
            smoke=smoke,
        )
        taken = archetype_taken(name, self.crafted)
        block_dupe = taken and not self.settings.allow_duplicate_archetypes
        if heavy_hit and deck_has_heavy_hit(self.crafted):
            block_dupe = True
        if steals and deck_has_steal(self.crafted):
            block_dupe = True
        if shields and deck_has_shield(self.crafted):
            block_dupe = True
        if poisons and deck_has_poison(self.crafted):
            block_dupe = True
        if lava and any(c.lava for c in self.crafted):
            block_dupe = True
        if reaper and any(c.reaper for c in self.crafted):
            block_dupe = True
        if vampire and deck_has_vampire(self.crafted):
            block_dupe = True
        if cure and any(c.cure for c in self.crafted):
            block_dupe = True
        if freeze and any(c.freeze for c in self.crafted):
            block_dupe = True
        if gamble and any(c.gamble for c in self.crafted):
            block_dupe = True
        if lullaby and any(c.lullaby for c in self.crafted):
            block_dupe = True
        if smoke and any(c.smoke for c in self.crafted):
            block_dupe = True
        if (
            self.settings.deck_size == DECK_SIZE
            and any(
                (
                    steals,
                    heavy_hit,
                    shields,
                    poisons,
                    lava,
                    reaper,
                    vampire,
                    cure,
                    freeze,
                    gamble,
                    lullaby,
                    smoke,
                )
            )
            and unique_card_total(self.crafted) >= MAX_UNIQUE_CARDS_IN_DECK
        ):
            block_dupe = True
        if shields and damage > 0:
            block_dupe = True
        if poisons and heal > 0:
            block_dupe = True
        self.preview.set_card(card, disabled=block_dupe)
        if block_dupe:
            if heavy_hit and deck_has_heavy_hit(self.crafted):
                msg = "Heavy Hit already in deck (attribute — one only)."
            elif steals and deck_has_steal(self.crafted):
                msg = "Steal already in deck (attribute — one only)."
            elif shields and deck_has_shield(self.crafted):
                msg = "Shield already in deck (attribute — one only)."
            elif poisons and deck_has_poison(self.crafted):
                msg = "Poison already in deck (attribute — one only)."
            elif lava and any(c.lava for c in self.crafted):
                msg = "Floor is Lava already in deck (one only)."
            elif reaper and any(c.reaper for c in self.crafted):
                msg = "Reaper already in deck (one only)."
            elif vampire and deck_has_vampire(self.crafted):
                msg = "Vampire already in deck (one only)."
            elif cure and any(c.cure for c in self.crafted):
                msg = "Cure already in deck (one only)."
            elif freeze and any(c.freeze for c in self.crafted):
                msg = "Freeze already in deck (one only)."
            elif gamble and any(c.gamble for c in self.crafted):
                msg = "Gamble already in deck (one only)."
            elif lullaby and any(c.lullaby for c in self.crafted):
                msg = "Lullaby already in deck (one only)."
            elif smoke and any(c.smoke for c in self.crafted):
                msg = "Smoke already in deck (one only)."
            elif (
                self.settings.deck_size == DECK_SIZE
                and any(
                    (
                        steals,
                        heavy_hit,
                        shields,
                        poisons,
                        lava,
                        reaper,
                        vampire,
                        cure,
                        freeze,
                        gamble,
                        lullaby,
                        smoke,
                    )
                )
                and unique_card_total(self.crafted) >= MAX_UNIQUE_CARDS_IN_DECK
            ):
                msg = f"A {DECK_SIZE}-card deck allows only {MAX_UNIQUE_CARDS_IN_DECK} unique cards."
            elif shields and damage > 0:
                msg = "Shield requires 0 damage (heal only)."
            elif poisons and heal > 0:
                msg = "Poison requires 0 heal (damage only)."
            else:
                msg = "Already in deck — pick another split."
            self.preview_status.configure(text=msg)
            self.preview.set_card(card, disabled=True)
        else:
            if taken and self.settings.allow_duplicate_archetypes:
                self.preview_status.configure(
                    text="Duplicate type allowed (deck above 7). Click the card to save it."
                )
            else:
                self.preview_status.configure(text="Click the card to save it.")
            self.preview.set_card(card, disabled=False)

    def _export_deck(self) -> None:
        assert self.settings is not None
        if (
            len(self.crafted) != self.settings.deck_size
            or not any(card.heal_any for card in self.crafted)
        ):
            messagebox.showinfo(
                "Export Deck",
                "Finish crafting your full deck before exporting it.",
            )
            return
        decks_dir = default_decks_dir(PROJECT_ROOT)
        decks_dir.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(
            title="Export deck",
            initialdir=str(decks_dir),
            defaultextension=".json",
            filetypes=[("Crash Out deck", "*.json"), ("All files", "*.*")],
            initialfile="my_deck.json",
        )
        if not path:
            return
        name = Path(path).stem.replace("_", " ").strip() or "Saved Deck"
        payload = build_deck_export(
            self.crafted,
            power_points=self.settings.power_points,
            deck_size=self.settings.deck_size,
            name=name,
        )
        try:
            saved = save_deck_file(path, payload)
        except OSError as exc:
            messagebox.showerror("Export failed", str(exc))
            return
        play_sfx(SFX_CRAFT)
        messagebox.showinfo(
            "Deck exported",
            f"Saved {payload['deck_size']} cards to:\n{saved}",
        )

    def _import_deck(self) -> None:
        assert self.settings is not None
        decks_dir = default_decks_dir(PROJECT_ROOT)
        decks_dir.mkdir(parents=True, exist_ok=True)
        path = filedialog.askopenfilename(
            title="Import deck",
            initialdir=str(decks_dir),
            filetypes=[("Crash Out deck", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            data = load_deck_file(path)
            cards, power_points, deck_name = validate_deck_export(data)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            messagebox.showerror("Import failed", str(exc))
            return

        # Keep match deck size; load craftables and continue Card Lab after them.
        target_size = self.settings.deck_size
        craft_slots = max(0, target_size - 1)
        craftables = [c for c in cards if not c.heal_any]
        notes: list[str] = []
        if power_points != self.settings.power_points:
            notes.append(
                f"Power points will change from {self.settings.power_points} to {power_points}."
            )
        if len(craftables) > craft_slots:
            notes.append(
                f"Only the first {craft_slots} craftable cards fit this match "
                f"(max cards {target_size}, including Mercy)."
            )
            craftables = craftables[:craft_slots]
        remaining = craft_slots - len(craftables)
        if remaining > 0:
            notes.append(
                f"You can keep crafting {remaining} more card(s) after the import."
            )
        else:
            notes.append("Deck is full — Mercy will be added and crafting will finish.")
        if self.crafted:
            notes.append("Your current unfinished cards will be replaced.")
        prompt = (
            f"Import '{deck_name}' ({len(craftables)} craftable card(s), "
            f"{power_points} PP) into a {target_size}-card deck?"
        )
        if notes:
            prompt += "\n\n" + "\n".join(notes)
        if not messagebox.askyesno("Import Deck", prompt):
            return

        self.settings.power_points = power_points
        for i, card in enumerate(craftables, start=1):
            card.id = i
            card.borrowed_from = None
            card.cooldown_remaining = 0
        self.crafted = list(craftables)
        self.craft_slot = len(self.crafted) + 1
        play_sfx(SFX_CRAFT)
        self.show_craft()

    def _randomize_crafted_deck(self) -> None:
        assert self.settings is not None
        if self.crafted and not messagebox.askyesno(
            "Randomize deck",
            "Replace your current unfinished cards with a random deck?",
        ):
            return

        pp = self.settings.power_points
        cards = self._make_random_crafted_deck(
            pp,
            vs_bot=self.settings.vs_bot,
            deck_size=self.settings.deck_size,
        )
        self.crafted = cards
        self.craft_slot = self.settings.deck_size
        self._craft_scale = None
        self._show_random_deck_roll(cards)

    def _randomize_all_decks(self) -> None:
        assert self.settings is not None
        if self.crafting_player != 1:
            return
        if self.crafted and not messagebox.askyesno(
            "Randomize all decks",
            "Replace the current deck and generate random cards for every player?",
            parent=self,
        ):
            return

        if self.settings.vs_bot:
            self.crafted = self._make_random_complete_deck(vs_bot=True)
            self._randomized_bot_deck = self._make_random_complete_deck(
                vs_bot=True
            )
            self.all_player_decks = []
        else:
            self.all_player_decks = [
                self._make_random_complete_deck(vs_bot=False)
                for _ in range(self.settings.player_count)
            ]
            self.crafted = []
            self._randomized_bot_deck = None
        self.player_names = []
        self.team_assignments = []
        self.team_display_names = {}
        self._craft_scale = None
        first_deck = (
            self.crafted if self.settings.vs_bot else self.all_player_decks[0]
        )
        self._show_random_deck_roll(
            first_deck,
            title="RANDOM ALL DECKS",
            final_status="ALL DECKS READY",
            on_complete=self._collect_random_all_player_info,
        )

    def _make_random_complete_deck(self, *, vs_bot: bool) -> list[Card]:
        assert self.settings is not None
        cards = self._make_random_crafted_deck(
            self.settings.power_points,
            vs_bot=vs_bot,
            deck_size=self.settings.deck_size,
        )
        cards.append(make_mercy_card(self.settings.deck_size, cards))
        return cards

    def _collect_random_all_player_info(self) -> None:
        assert self.settings is not None
        if self.settings.vs_bot:
            self._ask_player_name(1, self.start_match)
            return
        self._collect_random_player_info(1)

    def _collect_random_player_info(self, player_number: int) -> None:
        assert self.settings is not None
        on_name = lambda: self._continue_random_player_info(player_number)
        if self.team_mode:
            self._ask_player_team(
                player_number,
                lambda: self._ask_player_name(player_number, on_name),
            )
        else:
            self._ask_player_name(player_number, on_name)

    def _continue_random_player_info(self, player_number: int) -> None:
        assert self.settings is not None
        if player_number < self.settings.player_count:
            self._collect_random_player_info(player_number + 1)
            return
        self.start_match()

    def _make_random_crafted_deck(
        self,
        power_points: int,
        *,
        vs_bot: bool,
        deck_size: int,
        excluded_specials: set[str] | None = None,
    ) -> list[Card]:
        return make_random_crafted_deck(
            power_points,
            vs_bot=vs_bot,
            deck_size=deck_size,
            excluded_specials=excluded_specials,
        )

    def _show_random_deck_roll(
        self,
        cards: list[Card],
        *,
        title: str = "RANDOM DECK",
        final_status: str = "DECK LOCKED",
        on_complete: Callable[[], None] | None = None,
        finish_sfx: str = SFX_CRAFT,
    ) -> None:
        self.clear()
        theme = _theme()
        panel = tk.Frame(
            self._ui,
            bg=theme.panel_bg,
            highlightbackground=theme.panel_border,
            highlightthickness=3,
            padx=30,
            pady=24,
        )
        panel.pack(expand=True)
        tk.Label(
            panel,
            text=title,
            bg=theme.panel_bg,
            fg=theme.title_fg,
            font=(_font_family(), 22, "bold"),
        ).pack(pady=(0, 8))
        tk.Label(
            panel,
            text="Rolling your cards...",
            bg=theme.panel_bg,
            fg=theme.body_fg,
            font=(_font_family(), 13),
        ).pack(pady=(0, 14))

        reels = tk.Frame(panel, bg=theme.panel_bg)
        reels.pack()
        reel_faces: list[RoundedCardButton] = []
        for index in range(3):
            face = RoundedCardButton(
                reels,
                cards[(index + 1) % len(cards)],
                width=128,
                command=None,
            )
            face.pack(side="left", padx=10)
            reel_faces.append(face)

        status = tk.Label(
            panel,
            text="",
            bg=theme.panel_bg,
            fg=theme.title_fg,
            font=(_font_family(), 15, "bold"),
        )
        status.pack(pady=(12, 0))
        stop_steps = (8, 11, 14)

        def roll(step: int = 0) -> None:
            for index, face in enumerate(reel_faces):
                if step < stop_steps[index]:
                    face.set_card(cards[(step * 3 + index) % len(cards)])
                elif step == stop_steps[index]:
                    face.set_card(cards[index % len(cards)])

            if step < max(stop_steps):
                self.after(45 + step * 5, lambda: roll(step + 1))
                return

            status.configure(text=final_status)

            def finish_roll() -> None:
                play_sfx(finish_sfx)
                if on_complete is not None:
                    on_complete()
                else:
                    self.show_craft()

            self.after(500, finish_roll)

        roll()

    def save_crafted_card(self) -> None:
        assert self.settings is not None
        damage = self.damage_var.get()
        steals = self.steal_var.get()
        heavy_hit = self.heavy_hit_var.get()
        shields = self.shield_var.get()
        poisons = self.poison_var.get()
        lava = self.lava_var.get()
        reaper = self.reaper_var.get()
        vampire = self.vampire_var.get()
        cure = self.cure_var.get()
        freeze = self.freeze_var.get()
        gamble = self.gamble_var.get()
        lullaby = self.lullaby_var.get()
        smoke = self.smoke_var.get()
        try:
            card = craft_card(
                self.craft_slot,
                damage,
                self.settings.power_points,
                self.crafted,
                steals=steals,
                heavy_hit=heavy_hit,
                shields=shields,
                poisons=poisons,
                lava=lava,
                reaper=reaper,
                vampire=vampire,
                cure=cure,
                freeze=freeze,
                gamble=gamble,
                lullaby=lullaby,
                smoke=smoke,
                deck_size=self.settings.deck_size,
            )
        except ValueError as exc:
            play_sfx(SFX_DENY)
            messagebox.showwarning("Invalid card", str(exc))
            return
        play_sfx(SFX_CRAFT)
        self.crafted.append(card)
        self.craft_slot += 1
        self._craft_scale = None
        self.show_craft()

    def _finish_player_craft(self) -> None:
        assert self.settings is not None
        if self.team_mode:
            self._ask_player_team(
                self.crafting_player,
                lambda: self._ask_player_name(
                    self.crafting_player, self._complete_player_craft
                ),
            )
            return
        self._ask_player_name(self.crafting_player, self._complete_player_craft)

    def _ask_player_team(
        self, player_number: int, on_submit: Callable[[], None]
    ) -> None:
        assert self.settings is not None
        while True:
            team_name = simpledialog.askstring(
                f"Player {player_number} Team",
                "Enter a team name. Players using the same name join that team:",
                parent=self,
            )
            if team_name is None:
                return
            team_name = " ".join(team_name.split())
            if team_name:
                team_key = team_name.casefold()
                if (
                    self.team_mode
                    and player_number == self.settings.player_count
                    and self.team_assignments
                    and len(set(self.team_assignments + [team_key])) < 2
                ):
                    play_sfx(SFX_DENY)
                    messagebox.showerror(
                        "Not Enough Teams",
                        "At least two different teams are needed to start a match.",
                        parent=self,
                    )
                    continue
                break
            play_sfx(SFX_DENY)
            messagebox.showerror(
                "Invalid Team Name",
                "Enter a team name to continue.",
                parent=self,
            )

        self.team_assignments.append(team_key)
        self.team_display_names.setdefault(team_key, team_name)
        on_submit()

    def _complete_player_craft(self) -> None:
        assert self.settings is not None
        self.all_player_decks.append(list(self.crafted))
        self.crafted = []
        self.craft_slot = 1
        if self.crafting_player < self.settings.player_count:
            self.crafting_player += 1
            self.show_craft()
        else:
            self.start_match()

    def start_match(self) -> None:
        assert self.settings is not None
        self._cheat_saved_hands.clear()
        if self.game_mode == SURVIVAL_DRAFT_MODE:
            pass
        elif self.settings.vs_bot and self.game_mode != ZOMBIES_MODE:
            bot_deck = self._randomized_bot_deck or make_bot_deck(
                self.settings.power_points, self.settings.deck_size
            )
            self._randomized_bot_deck = None
            self.players = make_solo_players(
                self.crafted, bot_deck, self.settings.starting_hp
            )
        else:
            self.players = make_players_from_mixed_decks(
                self.all_player_decks, self.settings.starting_hp
            )
        if self.team_mode:
            team_sizes = {
                team: self.team_assignments.count(team)
                for team in set(self.team_assignments)
            }
            for index, team in enumerate(self.team_assignments):
                if index < len(self.players) and team_sizes[team] == 1:
                    player = self.players[index]
                    player.max_hp *= 2
                    player.hp = min(player.hp * 2, player.max_hp)
        for i, name in enumerate(self.player_names):
            if i < len(self.players):
                self.players[i].name = name
        self._zombie_human_count = len(self.players)
        self._zombie_indices = set()
        self._zombies_spawned = 0
        self._zombie_wave = 1 if self.game_mode == ZOMBIES_MODE else 0
        self._zombie_wave_waiting = False
        self._zombie_round_acted = set()
        self._match_kills = [0 for _ in self.players]
        self._match_damage = [0 for _ in self.players]
        self._leaderboard_pending = self.game_mode == "Standard"
        self._survival_kill_awarded = set()
        self._survival_match_awarded = False
        starting_player = random.choice(self.players[: self._zombie_human_count])
        self.active = self.players.index(starting_player)
        self._team_last_active = {}
        if (
            self.team_mode
            and len(self.team_assignments) == len(self.players)
        ):
            self._team_last_active[self.team_assignments[self.active]] = self.active
        self.pending_card = None
        self.pending_target_idx = None
        self._borrows = []
        self._game_log = (
            ["Survival Draft battle begins."]
            if self.game_mode == SURVIVAL_DRAFT_MODE
            else []
        )
        self._match_started_at = (
            None if self.game_mode == ZOMBIES_MODE else time.monotonic()
        )
        if self.game_mode == ZOMBIES_MODE:
            self._assign_jupiter_characters()
            self._stop_match_timer()
            if self.settings.vs_bot:
                play_sfx(SFX_MATCH_START)
            else:
                play_sfx(SFX_DEAL)
                play_sfx(SFX_MATCH_START, delay_ms=220)
            start_bgm()
            self._show_jupiter_role_reveal()
            return
        self._stop_match_timer()
        if self.settings.vs_bot:
            play_sfx(SFX_MATCH_START)
        else:
            play_sfx(SFX_DEAL)
            play_sfx(SFX_MATCH_START, delay_ms=220)
        start_bgm()
        self._start_player_roll(self.active)

    def _ask_player_name(
        self, player_number: int, on_submit: Callable[[], None]
    ) -> None:
        self._screen = "name"
        self.clear()
        default_name = f"player-{player_number}"
        theme = _theme()
        panel = tk.Frame(
            self._ui,
            bg=theme.panel_bg,
            highlightbackground=theme.panel_border,
            highlightthickness=3,
            padx=34,
            pady=28,
        )
        panel.pack(expand=True)
        tk.Label(
            panel,
            text=f"PLAYER {player_number} NAME",
            bg=theme.panel_bg,
            fg=theme.title_fg,
            font=(_font_family(), 20, "bold"),
        ).pack(pady=(0, 10))
        tk.Label(
            panel,
            text=f"Enter your name, or leave blank to use {default_name}.",
            bg=theme.panel_bg,
            fg=theme.body_fg,
            font=(_font_family(), 12),
        ).pack(pady=(0, 12))

        name_var = tk.StringVar()
        name_entry = ttk.Entry(
            panel,
            textvariable=name_var,
            width=24,
            font=(_font_family(), 16),
            style="Setup.TEntry",
        )
        name_entry.pack(pady=(0, 14))

        def submit(event: tk.Event | None = None) -> str | None:
            name = " ".join(name_var.get().split()) or default_name
            if self.game_mode == SURVIVAL_DRAFT_MODE and any(
                existing.casefold() == name.casefold()
                for existing in self.player_names
            ):
                play_sfx(SFX_DENY)
                messagebox.showerror(
                    "Duplicate Player Name",
                    "Survival Draft requires a unique name for every player.",
                    parent=self,
                )
                name_entry.focus_set()
                return "break" if event is not None else None
            self.player_names.append(name)
            on_submit()
            return "break" if event is not None else None

        name_entry.bind("<Return>", submit)
        ThemedArtButton(
            panel,
            "Continue",
            command=submit,
            width=180,
            height=48,
            palette="selected",
        ).pack()
        self.after_idle(name_entry.focus_set)


    def _start_player_roll(self, final_idx: int) -> None:
        self.clear()
        theme = _theme()
        panel = tk.Frame(
            self._ui,
            bg=theme.panel_bg,
            highlightbackground=theme.panel_border,
            highlightthickness=3,
            padx=34,
            pady=26,
        )
        panel.pack(expand=True)
        tk.Label(
            panel,
            text="STARTING PLAYER",
            bg=theme.panel_bg,
            fg=theme.title_fg,
            font=(_font_family(), 18, "bold"),
        ).pack(pady=(0, 12))
        slot = tk.Canvas(
            panel,
            width=150,
            height=150,
            bg=theme.screen_bg,
            highlightbackground=theme.panel_border,
            highlightthickness=2,
        )
        slot.pack()
        number = tk.Label(
            slot,
            text="1",
            bg=theme.screen_bg,
            fg=theme.title_fg,
            font=(_font_family(), 72, "bold"),
        )
        number.place(relx=0.5, rely=0.5, anchor="center")

        roll_count = (
            self._zombie_human_count
            if self.game_mode == ZOMBIES_MODE
            else len(self.players)
        )
        total_steps = player_roll_step_count(roll_count)
        roll_started_at = time.monotonic()
        roll_deadline = roll_started_at + PLAYER_ROLL_DURATION_MS / 1000

        def roll_label(player_idx: int) -> str:
            player = self.players[player_idx]
            default_name = f"player-{player_idx + 1}"
            if player.name == default_name:
                return str(player_idx + 1)
            letters = "".join(character for character in player.name if character.isalpha())
            return letters[:2].upper() or str(player_idx + 1)

        def roll(step: int = 0) -> None:
            now = time.monotonic()
            if step < total_steps and now < roll_deadline:
                shown_idx = (step * 3 + final_idx) % roll_count
                number.configure(text=roll_label(shown_idx))
                delay_ms = player_roll_frame_delay_ms(
                    roll_started_at, step, total_steps, now
                )
                self.after(delay_ms, lambda: roll(step + 1))
                return
            number.configure(text=roll_label(final_idx))
            play_sfx(SFX_TURN_START)
            def begin_match() -> None:
                if self.game_mode == ZOMBIES_MODE:
                    start_msg = "The Zombies are coming! "
                else:
                    start_msg = (
                        "Craftable cards shuffled and dealt! "
                        if not self.settings.vs_bot
                        else "Match started. "
                    )
                self.show_play(
                    start_msg + f"{self.players[final_idx].name}'s turn."
                )

            self.after(PLAYER_ROLL_REVEAL_MS, begin_match)

        roll()

    def _log_turn_banner(self, banner_msg: str) -> None:
        if not banner_msg:
            return
        entry = f"--- {banner_msg} ---"
        if not self._game_log or self._game_log[-1] != entry:
            self.append_log(entry)

    def _render_game_log(self) -> None:
        if self.log is None:
            return
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        lines = (
            self._player_deck_overview().splitlines()
            if self._log_view == "decks"
            else self._game_log
        )
        for line in lines:
            self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _trigger_log_debug_cheat(self) -> None:
        if not self.players:
            return
        player_idx = self.active
        player = self.players[player_idx]
        if not player.cheats_enabled and player.name.strip().casefold() != "kubix":
            self.append_log("DEBUG: Cheats are only available to kubix.")
            return
        player.cheats_enabled = not player.cheats_enabled
        if player.cheats_enabled:
            self._cheat_saved_hands[id(player)] = player.hand
            gun_id = max((card.id for card in player.hand), default=0) + 1
            player.hand = [
                Card(
                    id=gun_id,
                    name="Gun",
                    damage=1000,
                    heal=0,
                    pierces_shield=True,
                    no_cooldown=True,
                ),
                Card(
                    id=gun_id + 1,
                    name="Roulette",
                    damage=0,
                    heal=0,
                    no_cooldown=True,
                    roulette=True,
                ),
            ]
            player.cooldown_clear_turns = 0
            for card in player.hand:
                card.cooldown_remaining = 0
            self.append_log(
                f"DEBUG: {player.name}'s cheats enabled — Gun and Roulette deck equipped, no cooldowns and damage immunity active."
            )
        else:
            saved_hand = self._cheat_saved_hands.pop(id(player), None)
            if saved_hand is not None:
                player.hand = saved_hand
            self.append_log(f"DEBUG: {player.name}'s cheats disabled.")
        self.pending_card = None
        self.pending_target_idx = None
        self._hide_target_overlay()
        if self._hand_outer is not None and self._hand_outer.winfo_exists():
            self._refresh_hand_cards(player)
        for chip in self._hud_chips:
            chip._draw()
        self._render_game_log()

    def _refresh_hand_cards(self, player: Player) -> None:
        if self._hand_outer is None:
            return
        for face in self._card_faces:
            face.destroy()
        self._card_faces = []
        for card in player.hand:
            cooling = card_is_cooling(player, card)
            face = RoundedCardButton(
                self._hand_outer,
                card,
                disabled=cooling,
                command=(None if cooling else (lambda c=card: self.pick_card(c))),
                flip_on_hover=True,
            )
            self._card_faces.append(face)
        self._layout_hand_cards()

    def _on_log_keypress(self, event: tk.Event) -> None:
        key = (event.char or event.keysym or "").lower()
        if not key or not key.isalpha():
            self._log_cheat_buffer.clear()
            return
        target = "cmnd"
        if not self._log_cheat_buffer:
            if key == target[0]:
                self._log_cheat_buffer = [key]
            else:
                self._log_cheat_buffer.clear()
            return
        if key == target[len(self._log_cheat_buffer)]:
            self._log_cheat_buffer.append(key)
        elif key == target[0]:
            self._log_cheat_buffer = [key]
        else:
            self._log_cheat_buffer.clear()
        if len(self._log_cheat_buffer) == len(target):
            self._log_cheat_buffer.clear()
            self._trigger_log_debug_cheat()

    def show_play(self, banner_msg: str = "") -> None:
        self._cancel_bot_turn()
        self._screen = "play"
        self._play_banner = banner_msg
        self.clear()
        self._busy = False
        self.log = None
        player = self.players[self.active]
        if not self._game_log:
            self._game_log.append("Play a card, then choose a target.")
        self._log_turn_banner(banner_msg or f"Turn — {player.name}")

        self._ui_fill = True
        self.after_idle(self._relayout_ui)
        theme = _theme()
        tint = self._bg_tint or theme.screen_bg

        self._ui_front_wallpaper = True
        play_area = tk.Frame(self._ui, bg=tint)
        play_area.pack(fill="both", expand=True)
        self._install_widget_wallpaper(play_area, tint)

        hud_outer = tk.Frame(play_area, bg=tint)
        hud_outer.pack(fill="x", pady=(0, 10))
        health_bar = tk.Frame(hud_outer, bg=tint)
        health_bar.pack(anchor="center")
        self._hud_bar = health_bar
        self._hud_chips = []
        for i, p in enumerate(self.players):
            team_name = (
                self.team_display_names[self.team_assignments[i]]
                if self.team_mode
                else None
            )
            chip = PixelHudChip(
                health_bar,
                p,
                is_active=(i == self.active),
                team_name=team_name,
                status_icon_getter=self._get_status_icon,
            )
            chip.pack(side="left", padx=6)
            self._hud_chips.append(chip)

        ttk.Label(
            play_area,
            text=(
                "ZOMBIE TOWER"
                if self.game_mode == ZOMBIES_MODE
                else "CRASH OUT"
            ),
            style="Title.TLabel",
        ).pack()
        ttk.Label(
            play_area,
            text=banner_msg or f"Turn — {player.name}",
            style="Body.TLabel",
        ).pack(pady=(4, 0))
        self._match_timer_label = ttk.Label(
            play_area,
            text="Time: 00:00",
            style="Body.TLabel",
        )
        self._match_timer_label.pack(pady=(2, 6))
        self._update_match_timer()

        btn_row = tk.Frame(play_area, bg=_theme().screen_bg)
        btn_row.pack(pady=(0, 10))
        if self.game_mode == SURVIVAL_DRAFT_MODE:
            ThemedArtButton(
                btn_row,
                "Trade",
                command=self._show_survival_trade,
                width=130,
                height=44,
                palette="steal",
            ).pack(side="left", padx=6)
        if self.enable_game_log:
            ThemedArtButton(
                btn_row,
                "Log",
                command=self._show_log_overlay,
                width=140,
                height=44,
                palette="selected",
            ).pack(side="left", padx=6)
        ThemedArtButton(
            btn_row,
            "Reset Game",
            command=self._reset_game,
            width=180,
            height=44,
            palette="heavy_hit",
        ).pack(side="left", padx=6)
        ThemedArtButton(
            btn_row,
            "Surrender",
            command=self.surrender,
            width=150,
            height=44,
            palette="poison",
        ).pack(side="left", padx=6)

        action = tk.Frame(play_area, bg=_theme().screen_bg)
        action.pack(fill="both", expand=True)

        if self.game_mode == ZOMBIES_MODE and self._zombie_wave_waiting:
            ttk.Label(
                action,
                text=f"Floor {self._zombie_wave} cleared!",
                style="Body.TLabel",
            ).pack(pady=(40, 16))
            ThemedArtButton(
                action,
                text=f"Start Floor {self._zombie_wave + 1}",
                command=self._start_next_zombie_wave,
                width=260,
                height=56,
                palette="selected",
            ).pack()
            return

        if not player.alive:
            self.after(TURN_DELAY_MS, self.advance_turn)
            return

        if player.is_bot:
            ttk.Label(
                action, text="Bot is thinking...", style="Body.TLabel"
            ).pack()
            self._bot_turn_job = self.after(TURN_DELAY_MS, self.run_bot_turn)
            return

        ttk.Label(
            action,
            text="Your hand — hover a unique card to inspect it",
            style="Body.TLabel",
        ).pack()
        self._hand_outer = tk.Frame(action, bg=_theme().screen_bg)
        self._hand_outer.pack(fill="both", expand=True, pady=8)
        self._card_faces = []
        self._hand_outer.bind("<Configure>", self._layout_hand_cards)
        self._refresh_hand_cards(player)
        self.after_idle(self._layout_hand_cards)

    def _show_survival_trade(self) -> None:
        if (
            self.game_mode != SURVIVAL_DRAFT_MODE
            or self._screen != "play"
            or self._busy
            or not self.players
        ):
            return
        active_player = self.players[self.active]
        opponents = [
            index
            for index, player in enumerate(self.players)
            if index != self.active and player.alive
        ]
        if not active_player.alive or not opponents:
            messagebox.showinfo(
                "Trade unavailable",
                "There are no living opponents to trade with.",
                parent=self,
            )
            return

        self._screen = "survival_trade"
        self.clear()
        theme = _theme()
        center = self._open_menu_panel(theme.screen_bg)
        self._menu_text(
            center,
            "PROPOSE A TRADE",
            theme.screen_bg,
            fg=theme.title_fg,
            size=30,
            bold=True,
        )
        self._menu_text(
            center,
            "Offer one card for one card. The other player must accept; no "
            "Jelly Beans are exchanged. Proposing uses your turn if accepted "
            "or rejected.",
            theme.screen_bg,
            fg=theme.body_fg,
            size=15,
            wraplength=560,
            pady=(12, 16),
        )
        form = self._wallpaper_frame(center, theme.screen_bg)
        form.pack()
        target_labels = {
            f"{index + 1}: {self.players[index].name}": index
            for index in opponents
        }
        target_var = tk.StringVar(value=next(iter(target_labels)))
        ttk.Label(form, text="Player", style="SetupBody.TLabel").grid(
            row=0, column=0, sticky="e", padx=8, pady=8
        )
        target_picker = ttk.Combobox(
            form,
            textvariable=target_var,
            values=list(target_labels),
            state="readonly",
            width=24,
            font=(_font_family(), 14),
            style="Setup.TCombobox",
        )
        target_picker.grid(row=0, column=1, sticky="w", padx=8, pady=8)
        ttk.Label(form, text="Your card", style="SetupBody.TLabel").grid(
            row=1, column=0, sticky="e", padx=8, pady=8
        )
        own_cards = {
            f"{card.id}: {card.name}": card.id
            for card in active_player.hand
            if card.borrowed_from is None
        }
        own_var = tk.StringVar(value=next(iter(own_cards), ""))
        own_picker = ttk.Combobox(
            form,
            textvariable=own_var,
            values=list(own_cards),
            state="readonly",
            width=24,
            font=(_font_family(), 14),
            style="Setup.TCombobox",
        )
        own_picker.grid(row=1, column=1, sticky="w", padx=8, pady=8)
        ttk.Label(form, text="Request card", style="SetupBody.TLabel").grid(
            row=2, column=0, sticky="e", padx=8, pady=8
        )
        requested_cards: dict[str, int] = {}
        requested_var = tk.StringVar()
        requested_picker = ttk.Combobox(
            form,
            textvariable=requested_var,
            state="readonly",
            width=24,
            font=(_font_family(), 14),
            style="Setup.TCombobox",
        )
        requested_picker.grid(row=2, column=1, sticky="w", padx=8, pady=8)

        def update_requested_cards(_event: tk.Event | None = None) -> None:
            target_idx = target_labels.get(target_var.get())
            requested_cards.clear()
            if target_idx is not None:
                requested_cards.update(
                    {
                        f"{card.id}: {card.name}": card.id
                        for card in self.players[target_idx].hand
                        if card.borrowed_from is None
                    }
                )
            values = list(requested_cards)
            requested_picker.configure(values=values)
            requested_var.set(values[0] if values else "")

        target_picker.bind("<<ComboboxSelected>>", update_requested_cards)
        update_requested_cards()

        def propose() -> None:
            target_idx = target_labels.get(target_var.get())
            own_card_id = own_cards.get(own_var.get())
            requested_card_id = requested_cards.get(requested_var.get())
            if (
                target_idx is None
                or own_card_id is None
                or requested_card_id is None
            ):
                messagebox.showerror(
                    "Invalid trade",
                    "Select a player and one card from each hand.",
                    parent=self,
                )
                return
            self._survival_trade_offer = (
                self.active,
                target_idx,
                own_card_id,
                requested_card_id,
            )
            self.append_log(
                f"{active_player.name} offers {own_var.get()} "
                f"for {self.players[target_idx].name}'s card."
            )
            self._show_survival_trade_response()

        buttons = tk.Frame(center, bg=theme.screen_bg)
        buttons.pack(pady=(16, 0))
        ThemedArtButton(
            buttons,
            "Propose",
            command=propose,
            width=150,
            height=44,
            palette="selected",
        ).pack(side="left", padx=8)
        ThemedArtButton(
            buttons,
            "Cancel",
            command=lambda: self.show_play(self._play_banner),
            width=150,
            height=44,
            palette="normal",
        ).pack(side="left", padx=8)

    def _survival_card_by_id(self, player_idx: int, card_id: int) -> Card | None:
        return next(
            (card for card in self.players[player_idx].hand if card.id == card_id),
            None,
        )

    def _show_survival_trade_response(self) -> None:
        offer = self._survival_trade_offer
        if offer is None:
            return
        from_idx, to_idx, offered_id, requested_id = offer
        offered_card = self._survival_card_by_id(from_idx, offered_id)
        requested_card = self._survival_card_by_id(to_idx, requested_id)
        if offered_card is None or requested_card is None:
            messagebox.showerror(
                "Trade unavailable",
                "One of the selected cards is no longer available.",
                parent=self,
            )
            self._survival_trade_offer = None
            self.show_play(self._play_banner)
            return

        self._screen = "survival_trade_response"
        self.clear()
        theme = _theme()
        center = self._open_menu_panel(theme.screen_bg)
        self._menu_text(
            center,
            f"TRADE OFFER FOR {self.players[to_idx].name.upper()}",
            theme.screen_bg,
            fg=theme.title_fg,
            size=26,
            bold=True,
        )
        self._menu_text(
            center,
            (
                f"{self.players[from_idx].name} offers "
                f"{offered_card.name} for your {requested_card.name}.\n\n"
                f"{self.players[from_idx].name} has accepted by proposing. "
                "Accept to complete the exchange."
            ),
            theme.screen_bg,
            fg=theme.body_fg,
            size=18,
            wraplength=560,
            pady=(18, 20),
        )
        buttons = tk.Frame(center, bg=theme.screen_bg)
        buttons.pack()
        ThemedArtButton(
            buttons,
            "Accept Trade",
            command=self._accept_survival_trade,
            width=180,
            height=48,
            palette="selected",
        ).pack(side="left", padx=8)
        ThemedArtButton(
            buttons,
            "Reject Trade",
            command=self._reject_survival_trade,
            width=180,
            height=48,
            palette="poison",
        ).pack(side="left", padx=8)

    def _accept_survival_trade(self) -> None:
        offer = self._survival_trade_offer
        if offer is None:
            return
        from_idx, to_idx, offered_id, requested_id = offer
        offered_card = self._survival_card_by_id(from_idx, offered_id)
        requested_card = self._survival_card_by_id(to_idx, requested_id)
        if offered_card is None or requested_card is None:
            messagebox.showerror(
                "Trade unavailable",
                "One of the selected cards is no longer available.",
                parent=self,
            )
            self._survival_trade_offer = None
            self.show_play(self._play_banner)
            return

        self._detach_survival_trade_card(offered_card, from_idx)
        self._detach_survival_trade_card(requested_card, to_idx)
        self.players[from_idx].hand.remove(offered_card)
        self.players[to_idx].hand.remove(requested_card)
        offered_card.id = max(
            (card.id for card in self.players[to_idx].hand), default=0
        ) + 1
        requested_card.id = max(
            (card.id for card in self.players[from_idx].hand), default=0
        ) + 1
        self.players[to_idx].hand.append(offered_card)
        self.players[from_idx].hand.append(requested_card)
        self.append_log(
            f"{self.players[from_idx].name} and {self.players[to_idx].name} "
            "complete their card trade."
        )
        self._survival_trade_offer = None
        self.after_resolve()

    def _detach_survival_trade_card(self, card: Card, owner_idx: int) -> None:
        old_id = card.id
        owner = self.players[owner_idx]
        owner.freeze_card_cooling_ids.discard(old_id)
        owner.freeze_cooldown_turns.pop(old_id, None)
        if owner.last_card_id == old_id:
            owner.last_card_id = None
        for player in self.players:
            player.freeze_sources = [
                source
                for source in player.freeze_sources
                if not (
                    source.source_idx == owner_idx and source.card_id == old_id
                )
            ]
        card.cooldown_remaining = 0
        card.lava_marked = False
        card.borrowed_from = None

    def _reject_survival_trade(self) -> None:
        offer = self._survival_trade_offer
        if offer is None:
            return
        from_idx, to_idx, _offered_id, _requested_id = offer
        self.append_log(
            f"{self.players[to_idx].name} rejects "
            f"{self.players[from_idx].name}'s trade offer."
        )
        self._survival_trade_offer = None
        self.after_resolve()

    def surrender(self) -> None:
        if self._screen != "play" or self._busy or not self.players:
            return
        player = self.players[self.active]
        if not player.alive:
            return
        if not messagebox.askyesno(
            "Surrender",
            f"Are you sure you want {player.name} to surrender? They will be eliminated from this match.",
            parent=self,
        ):
            return
        self._cancel_bot_turn()
        self._hide_target_overlay()
        self.pending_card = None
        self.pending_target_idx = None
        before_hp = self._snapshot_hp()
        player.hp = 0
        self._record_new_deaths(before_hp, "Surrender")
        self.append_log(f"{player.name} surrenders.")
        self.after_resolve()

    def append_log(self, text: str) -> None:
        self._game_log.append(text)
        if self.log is None:
            return
        try:
            self.log.configure(state="normal")
            self.log.insert("end", text + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        except tk.TclError:
            pass

    def pick_card(self, card: Card) -> None:
        if self._busy:
            return
        player = self.players[self.active]
        if card_is_cooling(player, card):
            play_sfx(SFX_DENY)
            return
        self.pending_card = card
        play_sfx(SFX_CARD_PICK)
        targets = self._card_target_indices(card)
        if len(targets) == 1 and not card.heal_any:
            self.confirm_play(targets[0])
            return
        self._show_target_overlay(card)

    def confirm_play(self, target_idx: int) -> None:
        if self._busy or self.pending_card is None:
            return
        self._hide_target_overlay()
        card = self.pending_card
        player = self.players[self.active]
        mark_card_played(player, card)
        play_card_play_sfx(card)
        self.append_log(f"{player.name} plays {card.name}")
        is_teammate_target = (
            self.team_mode
            and target_idx != self.active
            and self.team_assignments[target_idx] == self.team_assignments[self.active]
        )
        target_description = (
            f"{self.players[target_idx].name} "
            f"({'cure' if card.cure else 'heal'} teammate only)"
            if is_teammate_target
            else describe_target(card, self.players, self.active, target_idx)
        )
        self.append_log(
            f"Target: {target_description}"
        )
        before_hp = self._snapshot_hp()
        if is_teammate_target:
            if card.cure:
                lines = resolve_card(
                    card,
                    self.players,
                    self.active,
                    target_idx,
                    self._borrows,
                    cure_target_idx=target_idx,
                )
            else:
                lines = resolve_team_heal(card, self.players[target_idx])
            for line in lines:
                self.append_log("  " + line)
        else:
            for line in resolve_play(
                card,
                self.players,
                self.active,
                target_idx,
                self._borrows,
                cure_target_idx=(
                    target_idx
                    if self.game_mode == ZOMBIES_MODE and card.cure
                    else None
                ),
                roulette_opponent_indices=(
                    sorted(self._zombie_indices)
                    if self.game_mode == ZOMBIES_MODE and card.roulette
                    else None
                ),
            ):
                self.append_log("  " + line)
        self._record_new_deaths(before_hp, card.name)
        self._award_survival_kills(before_hp, self.active)
        if self.__dict__.get("_leaderboard_pending", False):
            self._record_match_action_damage(before_hp, self.active)
        floated = self._show_hp_floaters(before_hp)
        self._complete_play(resolve_delay_ms=900 if floated else TURN_DELAY_MS)

    def run_bot_turn(self) -> None:
        self._bot_turn_job = None
        set_sfx_muted(True)
        try:
            player = self.players[self.active]
            choice = bot_choose_play(self.players, self.active, self.starting_hp)
            if choice is None:
                player.last_card_id = None
                self.append_log("Bot has no playable cards — skipped.")
                self._borrows, return_logs = return_expired_borrows(
                    self.players, self.active, self._borrows
                )
                for line in return_logs:
                    self.append_log("  " + line)
                for line in tick_turn_cooldowns(self.players, self.active):
                    self.append_log("  " + line)
                self.after(TURN_DELAY_MS, self.after_resolve)
                return
            card, target_idx, reason = choice
            mark_card_played(player, card)
            self.append_log(f"Bot plan: {reason}")
            self.append_log(f"Bot plays {card.name}")
            self.append_log(
                f"Target: {describe_target(card, self.players, self.active, target_idx)}"
            )
            before_hp = self._snapshot_hp()
            for line in resolve_card(
                card, self.players, self.active, target_idx, self._borrows
            ):
                self.append_log("  " + line)
            self._record_new_deaths(before_hp, card.name)
            self._award_survival_kills(before_hp, self.active)
            if self.__dict__.get("_leaderboard_pending", False):
                self._record_match_action_damage(before_hp, self.active)
            floated = self._show_hp_floaters(before_hp)
            self._borrows, return_logs = return_expired_borrows(
                self.players, self.active, self._borrows
            )
            for line in return_logs:
                self.append_log("  " + line)
            for line in tick_turn_cooldowns(self.players, self.active):
                self.append_log("  " + line)
            self.after(900 if floated else TURN_DELAY_MS, self.after_resolve)
        finally:
            set_sfx_muted(False)

    def after_resolve(self) -> None:
        if self.game_mode == ZOMBIES_MODE:
            self._zombie_round_acted.add(self.active)
        match_winner = self._match_winner_name()
        if match_winner is not None:
            self.show_game_over(match_winner)
            return
        if self.game_mode == ZOMBIES_MODE and self._zombie_wave_is_cleared():
            self._zombie_wave_waiting = True
            self.show_play(f"Floor {self._zombie_wave} cleared!")
            return
        self.advance_turn()

    def _match_winner_name(self) -> str | None:
        if self.game_mode == ZOMBIES_MODE:
            human_count = self._zombie_human_count
            if not any(player.alive for player in self.players[:human_count]):
                return "Zombies"
            return None
        if self.team_mode:
            living_teams = {
                self.team_assignments[index]
                for index, player in enumerate(self.players)
                if player.alive
            }
            if len(living_teams) == 1:
                team = next(iter(living_teams))
                return self.team_display_names[team]
            return None
        winner = check_winner(self.players)
        return winner.name if winner is not None else None


    def _next_turn_index(self) -> int | None:
        state = self.__dict__
        players = state["players"]
        active = state["active"]
        if state.get("game_mode") == ZOMBIES_MODE:
            human_count = state.get("_zombie_human_count", len(players))
            return next_alive_index(players[:human_count], active)
        assignments = state.get("team_assignments", [])
        if (
            state.get("team_mode", False)
            and len(assignments) == len(players)
        ):
            teams = list(dict.fromkeys(assignments))
            team_sizes = [assignments.count(team) for team in teams]
            if len(teams) == 2 and team_sizes[0] != team_sizes[1]:
                current_team = assignments[active]
                next_team = teams[(teams.index(current_team) + 1) % len(teams)]
                roster = [
                    index
                    for index, team in enumerate(assignments)
                    if team == next_team
                ]
                last_active = state.get("_team_last_active", {}).get(next_team)
                start = roster.index(last_active) + 1 if last_active in roster else 0
                for offset in range(len(roster)):
                    index = roster[(start + offset) % len(roster)]
                    if players[index].alive:
                        return index
        return next_alive_index(players, active)

    def _zombie_round_ready(self) -> bool:
        living_humans = {
            index
            for index, player in enumerate(
                self.players[: self._zombie_human_count]
            )
            if player.alive
        }
        return bool(living_humans) and living_humans.issubset(
            self._zombie_round_acted
        )

    def _run_zombie_round(self) -> None:
        damage = ZOMBIE_BASE_ATTACK_DAMAGE + (
            self._zombie_wave - 1
        ) * ZOMBIE_DAMAGE_PER_WAVE
        for zombie_idx in sorted(self._zombie_indices):
            zombie = self.players[zombie_idx]
            if not zombie.alive:
                continue
            before_hp = self._snapshot_hp()
            for line in tick_poisons_on_turn_start(zombie, self.players):
                self.append_log("  " + line)
            self._record_new_deaths(before_hp, "Poison")
            if not zombie.alive:
                continue
            if zombie.stun_turns > 0:
                zombie.stun_turns -= 1
                self.append_log(f"{zombie.name} is stunned and misses its attack.")
            else:
                living_humans = [
                    index
                    for index, player in enumerate(
                        self.players[: self._zombie_human_count]
                    )
                    if player.alive
                ]
                if not living_humans:
                    return
                target_idx = random.choice(living_humans)
                target = self.players[target_idx]
                self.append_log(
                    f"{zombie.name} attacks {target.name} for "
                    f"{damage} damage."
                )
                before_hp = self._snapshot_hp()
                for line in apply_damage(
                    target,
                    damage,
                    players=self.players,
                    source_frozen=zombie.freeze_skip_turns > 0,
                ):
                    self.append_log("  " + line)
                self._record_new_deaths(before_hp, "Zombies")
            for line in tick_freeze_on_turn_end(self.players, zombie_idx):
                self.append_log("  " + line)
            for line in tick_turn_cooldowns(self.players, zombie_idx):
                self.append_log("  " + line)

    def _zombie_wave_is_cleared(self) -> bool:
        return bool(self._zombie_indices) and not any(
            self.players[index].alive for index in self._zombie_indices
        )

    def _start_next_zombie_wave(self) -> None:
        if not self._zombie_wave_waiting:
            return
        self._zombie_wave_waiting = False
        self._zombie_wave += 1
        self._zombie_round_acted.clear()
        self.append_log(f"Floor {self._zombie_wave} begins.")
        self._apply_jupiter_wave_bonus()
        for zombie_idx in sorted(self._zombie_indices, reverse=True):
            if zombie_idx < len(self.players):
                del self.players[zombie_idx]
            if zombie_idx < len(self._hud_chips):
                self._hud_chips.pop(zombie_idx).destroy()
            self._death_causes.pop(zombie_idx, None)
        self._zombie_indices.clear()
        for _ in range(self._zombie_wave):
            self._spawn_zombie()
        self.advance_turn()

    def advance_turn(self) -> None:
        if self.game_mode == ZOMBIES_MODE and self._zombie_wave_waiting:
            self.show_play(f"Floor {self._zombie_wave} cleared!")
            return
        while True:
            if self.game_mode == ZOMBIES_MODE:
                winner = self._match_winner_name()
                if winner is not None:
                    self.show_game_over(winner)
                    return
                if self._zombie_round_ready():
                    self._zombie_round_acted.clear()
                    self._run_zombie_round()
                    winner = self._match_winner_name()
                    if winner is not None:
                        self.show_game_over(winner)
                        return
                    if self._zombie_wave_is_cleared():
                        self._zombie_wave_waiting = True
                        self.show_play(f"Floor {self._zombie_wave} cleared!")
                        return
            nxt = self._next_turn_index()
            if nxt is None:
                self.show_game_over(None)
                return
            self.active = nxt
            state = self.__dict__
            team_assignments = state.get("team_assignments", [])
            if (
                state.get("team_mode", False)
                and len(team_assignments) == len(self.players)
            ):
                state.setdefault("_team_last_active", {})[
                    team_assignments[self.active]
                ] = self.active
            before_hp = self._snapshot_hp()
            reaper_damage_callback = None
            if state.get("_leaderboard_pending", False) or (
                self.game_mode == SURVIVAL_DRAFT_MODE
            ):
                def reaper_damage_callback(
                    source_idx: int, target_idx: int, amount: int
                ) -> None:
                    if state.get("_leaderboard_pending", False):
                        self._record_match_damage(
                            source_idx, target_idx, amount
                        )
                    self._award_survival_kill(source_idx, target_idx)

            for line in tick_reaper_marks(
                self.players, on_damage=reaper_damage_callback
            ):
                self.append_log("  " + line)
            self._record_new_deaths(before_hp, "Reaper")
            if self.game_mode == ZOMBIES_MODE:
                winner = self._match_winner_name()
                if winner is not None:
                    self.show_game_over(winner)
                    return
            if not self.players[self.active].alive:
                winner = self._match_winner_name()
                if winner is not None:
                    self.show_game_over(winner)
                    return
                if self.game_mode == ZOMBIES_MODE:
                    self._zombie_round_acted.add(self.active)
                continue
            before_hp = self._snapshot_hp()
            poison_damage_callback = None
            if state.get("_leaderboard_pending", False) or (
                self.game_mode == SURVIVAL_DRAFT_MODE
            ):
                def poison_damage_callback(source_idx: int, amount: int) -> None:
                    if state.get("_leaderboard_pending", False):
                        self._record_match_damage(
                            source_idx, self.active, amount
                        )
                    self._award_survival_kill(source_idx, self.active)

            for line in tick_poisons_on_turn_start(
                self.players[self.active],
                self.players,
                on_damage=poison_damage_callback,
            ):
                self.append_log("  " + line)
            self._record_new_deaths(before_hp, "Poison")
            if not self.players[self.active].alive:
                winner = self._match_winner_name()
                if winner is not None:
                    self.show_game_over(winner)
                    return
                if self.game_mode == ZOMBIES_MODE:
                    self._zombie_round_acted.add(self.active)
                continue
            stunned_player = self.players[self.active]
            if stunned_player.stun_turns > 0:
                stunned_player.stun_turns -= 1
                self.append_log(
                    f"{stunned_player.name} is stunned and loses their turn."
                )
                if stunned_player.stun_turns > 0:
                    self.append_log(
                        f"  ({stunned_player.stun_turns} stun turn(s) remain.)"
                    )
                before_hp = self._snapshot_hp()
                self._borrows, return_logs = return_expired_borrows(
                    self.players, self.active, self._borrows
                )
                for line in return_logs:
                    self.append_log("  " + line)
                for line in tick_turn_cooldowns(self.players, self.active):
                    self.append_log("  " + line)
                self._record_new_deaths(before_hp, "Turn effects")
                winner = self._match_winner_name()
                if winner is not None:
                    self.show_game_over(winner)
                    return
                if self.game_mode == ZOMBIES_MODE:
                    self._zombie_round_acted.add(self.active)
                continue
            break
        if not self.players[self.active].is_bot:
            play_sfx(SFX_TURN_START)
        self.show_play(f"Turn — {self.players[self.active].name}")

    def show_game_over(self, winner: str | None) -> None:
        self._award_survival_match_win(winner)
        self._record_match_leaderboard(winner)
        self._screen = "game_over"
        self._game_over_winner = winner
        self._stop_match_timer()
        stop_bgm()
        self.clear()
        theme = _theme()
        vs_bot = self.settings is not None and self.settings.vs_bot
        zombies_mode = self.game_mode == ZOMBIES_MODE
        human_won = (
            winner == "Players"
            if zombies_mode
            else vs_bot and winner is not None and winner != BOT_NAME
        )
        if zombies_mode:
            bg = theme.win_bg if human_won else theme.lose_bg
            fg = "#e8f8ee" if human_won else "#ffe8e0"
            play_sfx(SFX_WIN if human_won else SFX_LOSE)
        elif vs_bot:
            bg = theme.win_bg if human_won else theme.lose_bg
            fg = "#e8f8ee" if human_won else "#ffe8e0"
            play_sfx(SFX_WIN if human_won else SFX_LOSE)
        else:
            bg = theme.screen_bg
            fg = theme.title_fg
            play_sfx(SFX_WIN if winner is not None else SFX_LOSE)
        self._set_screen_bg(bg)
        center = self._open_menu_panel(bg)
        if zombies_mode:
            title = "-=Players Win=-" if human_won else "-=Zombies Win=-"
        else:
            title = "-=You Win=-" if human_won else "-=Game Over=-"
        self._menu_text(
            center,
            title,
            bg,
            fg=fg,
            size=64,
            bold=True,
            pady=(0, 20),
        )
        elapsed = 0.0
        if self._match_started_at is not None:
            elapsed = max(0.0, time.monotonic() - self._match_started_at)
        self._menu_text(
            center,
            f"Match time: {format_elapsed_time(elapsed)}",
            bg,
            fg=fg,
            size=22,
            pady=(0, 6),
        )
        if self.game_mode == SURVIVAL_DRAFT_MODE:
            balances = "\n".join(
                f"{player.name}: {player.jelly_beans} Jelly Beans"
                for player in self.players
            )
            self._menu_text(
                center,
                balances,
                bg,
                fg=fg,
                size=16,
                pady=(4, 8),
            )
        if zombies_mode:
            msg = (
                "All Zombies have been defeated!"
                if human_won
                else "The Zombies eliminated all players."
            )
            self._menu_text(
                center,
                msg,
                bg,
                fg=fg,
                size=24,
                pady=20,
            )
        elif not human_won:
            msg = f"{winner} wins!" if winner else "No one left standing."
            self._menu_text(
                center,
                msg,
                bg,
                fg=fg,
                size=24,
                pady=20,
            )
        for index, p in enumerate(self.players):
            team_label = ""
            if self.team_mode and index < len(self.team_assignments):
                team_label = f" ({self.team_display_names[self.team_assignments[index]]})"
            if p.alive:
                status = "∞ HP" if p.cheats_enabled else f"{p.hp}/{p.max_hp} HP"
            else:
                cause = self._death_causes.get(index, "unknown cause")
                status = (
                    "OUT — womp womp"
                    if cause.casefold() == "gun"
                    else f"OUT — {cause}"
                )
            self._menu_text(
                center,
                f"{p.name}{team_label}: {status}",
                bg,
                fg=fg,
                size=24,
                pady=4,
            )
        btn_row = self._wallpaper_frame(center, bg)
        btn_row.pack(pady=(24, 0))
        ThemedArtButton(
            btn_row,
            "Reset Game",
            command=self._reset_game,
            width=200,
            height=52,
            palette="heavy_hit",
            bg=bg,
        ).pack(side="left", padx=8)
        ThemedArtButton(
            btn_row,
            "Quit",
            command=self.destroy,
            width=140,
            height=52,
            palette="normal",
            bg=bg,
        ).pack(side="left", padx=8)


def main() -> None:
    app = CrashOutApp()
    app.mainloop()


if __name__ == "__main__":
    main()
