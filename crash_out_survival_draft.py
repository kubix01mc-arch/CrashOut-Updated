"""Persistent Jelly Bean balances for Survival Draft."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from crash_out_themes import CONFIG_DIR

SURVIVAL_DRAFT_PATH = CONFIG_DIR / "survival_draft.sqlite3"
STARTING_JELLY_BEANS = 500


class SurvivalDraftStore:
    def __init__(self, path: Path | str = SURVIVAL_DRAFT_PATH) -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_balances (
                name_key TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                jelly_beans INTEGER NOT NULL CHECK (jelly_beans >= 0)
            )
            """
        )
        return connection

    @staticmethod
    def _clean_name(name: str) -> tuple[str, str]:
        clean_name = " ".join(name.split())
        name_key = clean_name.casefold()
        if not name_key:
            raise ValueError("Player name cannot be empty.")
        return clean_name, name_key

    def get_or_create_balance(
        self, name: str, initial_balance: int = STARTING_JELLY_BEANS
    ) -> int:
        clean_name, name_key = self._clean_name(name)
        if initial_balance < 0:
            raise ValueError("Initial balance cannot be negative.")
        with closing(self._connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO player_balances
                        (name_key, name, jelly_beans)
                    VALUES (?, ?, ?)
                    """,
                    (name_key, clean_name, initial_balance),
                )
                row = connection.execute(
                    "SELECT jelly_beans FROM player_balances WHERE name_key = ?",
                    (name_key,),
                ).fetchone()
                if row is None:
                    raise sqlite3.DatabaseError(
                        "Could not read the player's Survival Draft balance."
                    )
                return int(row[0])

    def set_balance(self, name: str, balance: int) -> None:
        clean_name, name_key = self._clean_name(name)
        if balance < 0:
            raise ValueError("Balance cannot be negative.")
        with closing(self._connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO player_balances (name_key, name, jelly_beans)
                    VALUES (?, ?, ?)
                    ON CONFLICT(name_key) DO UPDATE SET
                        name = excluded.name,
                        jelly_beans = excluded.jelly_beans
                    """,
                    (name_key, clean_name, balance),
                )

    def adjust_balance(
        self, name: str, change: int, initial_balance: int = STARTING_JELLY_BEANS
    ) -> int:
        clean_name, name_key = self._clean_name(name)
        if initial_balance < 0:
            raise ValueError("Initial balance cannot be negative.")
        with closing(self._connect()) as connection:
            with connection:
                row = connection.execute(
                    "SELECT jelly_beans FROM player_balances WHERE name_key = ?",
                    (name_key,),
                ).fetchone()
                balance = int(row[0]) if row is not None else initial_balance
                updated_balance = balance + change
                if updated_balance < 0:
                    raise ValueError("Balance cannot be negative.")
                connection.execute(
                    """
                    INSERT INTO player_balances (name_key, name, jelly_beans)
                    VALUES (?, ?, ?)
                    ON CONFLICT(name_key) DO UPDATE SET
                        name = excluded.name,
                        jelly_beans = excluded.jelly_beans
                    """,
                    (name_key, clean_name, updated_balance),
                )
                return updated_balance
