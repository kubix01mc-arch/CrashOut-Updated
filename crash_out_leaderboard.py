"""Local, persistent leaderboards for desktop matches."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from crash_out_themes import CONFIG_DIR

LEADERBOARD_PATH = CONFIG_DIR / "leaderboard.sqlite3"


@dataclass(frozen=True)
class LeaderboardEntry:
    name: str
    solo_wins: int
    team_wins: int
    solo_kills: int
    team_kills: int
    solo_damage: int
    team_damage: int


class LeaderboardStore:
    def __init__(self, path: Path | str = LEADERBOARD_PATH) -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_stats (
                name_key TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                solo_wins INTEGER NOT NULL DEFAULT 0,
                team_wins INTEGER NOT NULL DEFAULT 0,
                solo_kills INTEGER NOT NULL DEFAULT 0,
                team_kills INTEGER NOT NULL DEFAULT 0,
                solo_damage INTEGER NOT NULL DEFAULT 0,
                team_damage INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS recorded_matches (
                match_id TEXT PRIMARY KEY
            )
            """
        )
        return connection

    def record_match(
        self,
        players: Iterable[tuple[str, bool, int, int]],
        *,
        teams: bool,
        match_id: str | None = None,
    ) -> None:
        prefix = "team" if teams else "solo"
        win_column = f"{prefix}_wins"
        kill_column = f"{prefix}_kills"
        damage_column = f"{prefix}_damage"
        grouped: dict[str, tuple[str, bool, int, int]] = {}
        for name, won, kills, damage in players:
            clean_name = name.strip()
            name_key = clean_name.casefold()
            if not name_key:
                continue
            previous = grouped.get(name_key)
            if previous is None:
                grouped[name_key] = (
                    clean_name,
                    won,
                    max(0, kills),
                    max(0, damage),
                )
            else:
                grouped[name_key] = (
                    clean_name,
                    previous[1] or won,
                    previous[2] + max(0, kills),
                    previous[3] + max(0, damage),
                )

        statement = f"""
            INSERT INTO player_stats (
                name_key, name, {win_column}, {kill_column}, {damage_column}
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name_key) DO UPDATE SET
                name = excluded.name,
                {win_column} = player_stats.{win_column} + excluded.{win_column},
                {kill_column} = player_stats.{kill_column} + excluded.{kill_column},
                {damage_column} = player_stats.{damage_column} + excluded.{damage_column}
        """
        with closing(self._connect()) as connection:
            with connection:
                if match_id:
                    inserted = connection.execute(
                        "INSERT OR IGNORE INTO recorded_matches (match_id) VALUES (?)",
                        (match_id,),
                    )
                    if inserted.rowcount == 0:
                        return
                for name_key, (name, won, kills, damage) in grouped.items():
                    if not won and kills == 0 and damage == 0:
                        continue
                    connection.execute(
                        statement,
                        (name_key, name, int(won), kills, damage),
                    )

    def entries(self, metric: str) -> list[LeaderboardEntry]:
        metric_columns = {
            "wins": ("solo_wins", "team_wins"),
            "kills": ("solo_kills", "team_kills"),
            "damage": ("solo_damage", "team_damage"),
        }
        try:
            solo_column, team_column = metric_columns[metric]
        except KeyError as exc:
            raise ValueError(f"Unknown leaderboard metric: {metric}") from exc

        query = f"""
            SELECT name, solo_wins, team_wins, solo_kills, team_kills,
                   solo_damage, team_damage
            FROM player_stats
            ORDER BY ({solo_column} + {team_column}) DESC, name_key COLLATE NOCASE
        """
        with closing(self._connect()) as connection:
            rows = connection.execute(query).fetchall()
        return [
            LeaderboardEntry(
                name=row["name"],
                solo_wins=row["solo_wins"],
                team_wins=row["team_wins"],
                solo_kills=row["solo_kills"],
                team_kills=row["team_kills"],
                solo_damage=row["solo_damage"],
                team_damage=row["team_damage"],
            )
            for row in rows
        ]

    def delete_player(self, name: str) -> bool:
        name_key = name.strip().casefold()
        if not name_key:
            return False
        with closing(self._connect()) as connection:
            with connection:
                cursor = connection.execute(
                    "DELETE FROM player_stats WHERE name_key = ?",
                    (name_key,),
                )
                return cursor.rowcount > 0
