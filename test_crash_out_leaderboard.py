import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import CrashOut_Resources as rules
from crash_out_leaderboard import LeaderboardStore
from crash_out_window import CrashOutApp


class LeaderboardStoreTests(unittest.TestCase):
    def test_records_metrics_by_mode_and_deletes_names_case_insensitively(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = LeaderboardStore(Path(directory) / "stats.sqlite3")
            store.record_match(
                [
                    ("Alice", True, 1, 120),
                    ("ALICE", False, 1, 20),
                    ("Bob", False, 2, 200),
                ],
                teams=False,
            )
            store.record_match(
                [("Alice", True, 0, 40)],
                teams=True,
            )

            entries = {entry.name.casefold(): entry for entry in store.entries("wins")}
            self.assertEqual(entries["alice"].solo_wins, 1)
            self.assertEqual(entries["alice"].team_wins, 1)
            self.assertEqual(entries["alice"].solo_kills, 2)
            self.assertEqual(entries["alice"].solo_damage, 140)
            self.assertEqual(entries["bob"].solo_wins, 0)
            self.assertEqual(store.entries("damage")[0].name.casefold(), "bob")

            self.assertTrue(store.delete_player("aLiCe"))
            self.assertFalse(store.delete_player("Alice"))
            self.assertEqual([entry.name for entry in store.entries("wins")], ["Bob"])

    def test_rejects_unknown_metric(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = LeaderboardStore(Path(directory) / "stats.sqlite3")
            with self.assertRaises(ValueError):
                store.entries("streak")


class MatchLeaderboardTests(unittest.TestCase):
    def test_team_damage_excludes_teammates_and_win_credits_entire_team(self) -> None:
        app = CrashOutApp.__new__(CrashOutApp)
        store = Mock()
        app.__dict__.update(
            players=[
                rules.Player("Player 1", 500, 500),
                rules.Player("Player 2", 400, 500),
                rules.Player("Player 3", 0, 500),
            ],
            team_assignments=["A", "A", "B"],
            game_mode="Standard",
            team_mode=True,
            _match_kills=[0, 0, 0],
            _match_damage=[0, 0, 0],
            _leaderboard_pending=True,
            _leaderboard_store=store,
            _death_causes={},
        )

        app._record_match_action_damage([500, 500, 70], 0)
        app._record_match_leaderboard("Team A")
        app._record_match_leaderboard("Team A")

        self.assertEqual(app._match_damage, [70, 0, 0])
        self.assertEqual(app._match_kills, [1, 0, 0])
        self.assertFalse(app._leaderboard_pending)
        store.record_match.assert_called_once_with(
            [
                ("Player 1", True, 1, 70),
                ("Player 2", True, 0, 0),
                ("Player 3", False, 0, 0),
            ],
            teams=True,
        )

    def test_solo_winner_receives_solo_win(self) -> None:
        app = CrashOutApp.__new__(CrashOutApp)
        store = Mock()
        app.__dict__.update(
            players=[
                rules.Player("Winner", 200, 500),
                rules.Player("Loser", 0, 500),
            ],
            team_assignments=[],
            game_mode="Standard",
            team_mode=False,
            _match_kills=[0, 1],
            _match_damage=[0, 200],
            _leaderboard_pending=True,
            _leaderboard_store=store,
        )

        app._record_match_leaderboard("Winner")

        store.record_match.assert_called_once_with(
            [
                ("Winner", True, 0, 0),
                ("Loser", False, 1, 200),
            ],
            teams=False,
        )

    def test_poison_and_reaper_report_attributed_damage(self) -> None:
        source = rules.Player("Source", 30, 100)
        poisoned = rules.Player("Poisoned", 10, 100)
        rules.apply_poison(poisoned, 25, turns=1, source_idx=0)
        poison_events: list[tuple[int, int]] = []
        rules.tick_poisons_on_turn_start(
            poisoned,
            [source, poisoned],
            on_damage=lambda source_idx, amount: poison_events.append(
                (source_idx, amount)
            ),
        )
        self.assertEqual(poison_events, [(0, 10)])

        target = rules.Player(
            "Reaper target",
            20,
            100,
            reaper_marks=[rules.ActiveReaper(0, 1, turns_left=1)],
        )
        reaper_events: list[tuple[int, int, int]] = []
        rules.tick_reaper_marks(
            [source, target],
            on_damage=lambda source_idx, target_idx, amount: reaper_events.append(
                (source_idx, target_idx, amount)
            ),
        )
        self.assertEqual(reaper_events, [(0, 1, 20)])


if __name__ == "__main__":
    unittest.main()
