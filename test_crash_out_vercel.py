import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from CrashOut_Resources import (
    ActiveBorrow,
    ActivePoison,
    ActiveReaper,
    ActiveVampireMark,
    Card,
    FreezeSource,
    MatchSettings,
    Player,
    build_deck_export,
    make_mercy_card,
    make_random_crafted_deck,
)
from crash_out_leaderboard import LeaderboardStore
from server import storage
from server.session import MatchSession, Seat
from crash_out_survival_draft import SurvivalDraftStore


class MatchSessionStorageTests(unittest.TestCase):
    def test_round_trip_preserves_nested_match_state(self) -> None:
        card = Card(
            id=1,
            name="Freeze",
            damage=20,
            heal=10,
            freeze=True,
            cooldown_remaining=2,
        )
        borrowed = Card(id=2, name="Borrowed", damage=30, heal=0)
        session = MatchSession(
            code="123456",
            host_token="host-token",
            phase="play",
            settings=MatchSettings(2, 500, 100, 3),
            seats={
                0: Seat(0, "Host", "host-token", True, [card]),
                1: Seat(1, "Friend", "friend-token", True, [borrowed]),
            },
            players=[
                Player(
                    "Host",
                    450,
                    1000,
                    hand=[card],
                    poisons=[ActivePoison(10, 2, 1)],
                    reaper_marks=[ActiveReaper(0, 1, 3)],
                    vampire_marks=[ActiveVampireMark(1, 2)],
                    freeze_sources=[FreezeSource(1, card.id)],
                    freeze_card_cooling_ids={card.id},
                    freeze_cooldown_turns={card.id: 2},
                ),
                Player("Friend", 500, 1000, hand=[borrowed]),
            ],
            active=1,
            borrows=[ActiveBorrow(borrowed, 0, 1, 1)],
            log=["Match started."],
            pending_card_id=card.id,
        )

        restored = MatchSession.from_json(session.to_json())

        self.assertEqual(restored, session)
        self.assertEqual(
            restored.view_for("host-token"),
            session.view_for("host-token"),
        )

    @staticmethod
    def _finish_two_player_decks(session: MatchSession) -> None:
        seats = [session.seats[index] for index in range(2)]
        for seat in seats:
            session.craft_next(seat.token, damage=0)
            session.craft_next(seat.token, damage=100)
            session.finish_craft(seat.token)

    def test_team_mode_buffs_solo_teams_at_match_start(self) -> None:
        session = MatchSession()
        session.settings = MatchSettings(2, 500, 100, 3)
        session.team_mode = True
        host = session.join("Host", preferred_seat=0, team_name="Red")
        session.host_token = host.token
        session.join("Friend", preferred_seat=1, team_name="Blue")

        session.start_craft(host.token)
        self._finish_two_player_decks(session)

        self.assertEqual(session.phase, "play")
        self.assertEqual(session.team_assignments, ["red", "blue"])
        self.assertEqual([player.hp for player in session.players], [1000, 1000])
        self.assertEqual([player.max_hp for player in session.players], [2000, 2000])

    def test_standard_match_randomizes_starting_player(self) -> None:
        session = MatchSession()
        session.settings = MatchSettings(2, 500, 100, 3)
        host = session.join("Host", preferred_seat=0)
        session.host_token = host.token
        session.join("Friend", preferred_seat=1)
        session.start_craft(host.token)
        self._finish_two_player_decks(session)

        with patch("server.session.random.randrange", return_value=1):
            session._begin_play()

        self.assertEqual(session.active, 1)

    def test_random_all_builds_complete_online_decks_and_starts_match(self) -> None:
        session = MatchSession()
        session.settings = MatchSettings(2, 500, 100, 3)
        host = session.join("Host", preferred_seat=0)
        session.host_token = host.token
        session.join("Friend", preferred_seat=1)
        session.start_craft(host.token)

        session.randomize_all_decks(host.token)

        self.assertEqual(session.phase, "play")
        self.assertTrue(all(len(seat.deck) == 3 for seat in session.seats.values()))
        self.assertTrue(all(seat.deck[-1].heal_any for seat in session.seats.values()))
        self.assertTrue(session.match_started_at is not None)

    def test_imported_deck_can_be_finished_and_exported(self) -> None:
        session = MatchSession()
        session.settings = MatchSettings(2, 500, 50, 3)
        host = session.join("Host", preferred_seat=0)
        session.host_token = host.token
        session.join("Friend", preferred_seat=1)
        session.start_craft(host.token)
        craftables = make_random_crafted_deck(
            100, vs_bot=False, deck_size=3
        )
        deck = build_deck_export(
            [*craftables, make_mercy_card(3, craftables)],
            power_points=100,
            deck_size=3,
            name="Imported",
        )

        message = session.import_deck(host.token, deck)
        session.finish_craft(host.token)
        exported = session.export_deck(host.token)

        self.assertIn("Imported", message)
        self.assertEqual(session.settings.power_points, 100)
        self.assertEqual(len(session.seats[0].deck), 3)
        self.assertEqual(exported["power_points"], 100)
        self.assertEqual(exported["name"], "Host's Deck")

    def test_surrender_eliminates_active_player_and_resolves_winner(self) -> None:
        session = MatchSession()
        session.settings = MatchSettings(2, 500, 100, 3)
        host = session.join("Host", preferred_seat=0)
        session.host_token = host.token
        friend = session.join("Friend", preferred_seat=1)
        session.start_craft(host.token)
        self._finish_two_player_decks(session)
        session.active = 0

        session.surrender(host.token)

        self.assertEqual(session.players[0].hp, 0)
        self.assertEqual(session.phase, "game_over")
        self.assertEqual(session.winner_name, "Friend")
        with self.assertRaises(RuntimeError):
            session.surrender(friend.token)

    def test_surrender_advances_zombie_turn_then_ends_for_zombies(self) -> None:
        session = MatchSession()
        session.game_mode = "Zombie Tower"
        session.settings = MatchSettings(2, 500, 100, 3)
        host = session.join("Host", preferred_seat=0)
        session.host_token = host.token
        friend = session.join("Friend", preferred_seat=1)
        session.start_craft(host.token)
        self._finish_two_player_decks(session)
        session.active = 0

        session.surrender(host.token)
        self.assertEqual(session.phase, "play")
        self.assertEqual(session.active, 1)
        session.surrender(friend.token)

        self.assertEqual(session.phase, "game_over")
        self.assertEqual(session.winner_name, "Zombies")

    def test_standard_match_records_damage_kills_and_winner(self) -> None:
        session = MatchSession()
        session.game_mode = "Standard"
        session.phase = "play"
        session.players = [
            Player(
                "Host",
                500,
                1000,
                hand=[Card(id=1, name="Strike", damage=100, heal=0)],
            ),
            Player("Friend", 50, 1000),
        ]
        session.active = 0
        session.leaderboard_pending = True
        session.match_kills = [0, 0]
        session.match_damage = [0, 0]

        session._execute_play(session.players[0].hand[0], 1)
        session.prepare_leaderboard_records()

        self.assertEqual(session.phase, "game_over")
        self.assertEqual(
            session.leaderboard_records,
            [
                {"name": "Host", "won": True, "kills": 1, "damage": 50},
                {"name": "Friend", "won": False, "kills": 0, "damage": 0},
            ],
        )
        restored = MatchSession.from_json(session.to_json())
        self.assertEqual(restored.leaderboard_records, session.leaderboard_records)

    def test_team_healing_ignores_damage_when_targeting_teammate(self) -> None:
        session = MatchSession()
        session.settings = MatchSettings(3, 500, 100, 3)
        session.team_mode = True
        host = session.join("Host", preferred_seat=0, team_name="Red")
        session.host_token = host.token
        session.join("Guest", preferred_seat=1, team_name="Blue")
        session.join("Ally", preferred_seat=2, team_name="Red")
        card = Card(id=1, name="Split", damage=40, heal=60)
        session.phase = "play"
        session.players = [
            Player("Host", 500, 1000, hand=[card]),
            Player("Guest", 500, 1000),
            Player("Ally", 400, 1000),
        ]
        session.team_assignments = ["red", "blue", "red"]
        session.team_display_names = {"red": "Red", "blue": "Blue"}
        session.active = 0

        session.play_card(host.token, card.id)
        session.choose_target(host.token, 2)

        self.assertEqual(session.players[1].hp, 500)
        self.assertEqual(session.players[2].hp, 460)
        self.assertEqual(session.active, 1)

    def test_zombie_tower_targets_separate_zombies_and_human_heals(self) -> None:
        session = MatchSession()
        session.game_mode = "Zombie Tower"
        session.phase = "play"
        session.zombie_human_count = 1
        session.zombie_indices = {1}
        session.players = [
            Player("Host", 500, 1000),
            Player("Zombie 1", 500, 500, is_keis=True),
        ]

        self.assertEqual(
            session._valid_target_indices(
                Card(id=1, name="Strike", damage=50, heal=0)
            ),
            [1],
        )
        self.assertEqual(
            session._valid_target_indices(
                Card(id=2, name="Mercy", damage=0, heal=25, heal_any=True)
            ),
            [0],
        )
        self.assertEqual(
            session._valid_target_indices(
                Card(id=3, name="Heal", damage=0, heal=50)
            ),
            [0],
        )

    def test_zombie_tower_spawns_horde_and_starts_next_floor(self) -> None:
        session = MatchSession()
        session.game_mode = "Zombie Tower"
        session.settings = MatchSettings(2, 500, 100, 3)
        host = session.join("Host", preferred_seat=0)
        session.host_token = host.token
        session.join("Friend", preferred_seat=1)

        session.start_craft(host.token)
        self._finish_two_player_decks(session)

        self.assertEqual(session.phase, "play")
        self.assertEqual(session.zombie_indices, {2})
        self.assertTrue(session.players[2].is_keis)
        session.players[2].hp = 0
        self.assertTrue(session._advance_zombie_round())
        self.assertEqual(session.phase, "floor_clear")

        session.start_next_floor(host.token)

        self.assertEqual(session.zombie_floor, 2)
        self.assertEqual(len(session.zombie_indices), 2)
        self.assertEqual(
            [session.players[index].hp for index in sorted(session.zombie_indices)],
            [550, 550],
        )

    def test_survival_draft_auction_spends_balance_and_awards_card(self) -> None:
        session = MatchSession()
        session.game_mode = "Survival Draft"
        session.settings = MatchSettings(2, 500, 100, 3)
        host = session.join("Host", preferred_seat=0)
        session.host_token = host.token
        guest = session.join("Guest", preferred_seat=1)

        session.start_craft(host.token, survival_balances={0: 500, 1: 500})
        session.submit_survival_bid(host.token, 1)
        session.pass_survival_bid(guest.token)

        self.assertEqual(session.phase, "auction")
        self.assertEqual(len(session.players[0].hand), 1)
        self.assertEqual(session.players[0].jelly_beans, 499)
        self.assertEqual(session.survival_balance_changes, {"host": -1})

    def test_survival_trade_requires_recipient_and_consumes_offerers_turn(self) -> None:
        session = MatchSession()
        session.game_mode = "Survival Draft"
        session.settings = MatchSettings(2, 500, 100, 3)
        host = session.join("Host", preferred_seat=0)
        session.host_token = host.token
        guest = session.join("Guest", preferred_seat=1)
        session.phase = "play"
        session.players = [
            Player(
                "Host",
                500,
                1000,
                hand=[Card(id=1, name="Strike", damage=50, heal=0)],
            ),
            Player(
                "Guest",
                500,
                1000,
                hand=[Card(id=1, name="Heal", damage=0, heal=50)],
            ),
        ]
        session.active = 0

        session.offer_survival_trade(host.token, 1, 1)

        self.assertEqual(session.phase, "trade_response")
        with self.assertRaises(PermissionError):
            session.respond_survival_trade(
                host.token,
                accept=False,
            )
        session.respond_survival_trade(
            guest.token,
            accept=True,
            requested_card_id=1,
        )

        self.assertEqual(session.phase, "play")
        self.assertEqual(session.active, 1)
        self.assertEqual(session.players[0].hand[0].name, "Heal")
        self.assertEqual(session.players[1].hand[0].name, "Strike")


class SharedStorageTests(unittest.IsolatedAsyncioTestCase):
    async def test_player_balance_persists_in_local_store(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            local_store = SurvivalDraftStore(
                Path(temp_dir) / "survival_balances.sqlite3"
            )
            with (
                patch.dict(os.environ, {"VERCEL": "0"}, clear=True),
                patch.object(storage, "_local_survival_store", local_store),
            ):
                balance = await storage.get_player_balance("CrashOut Test Player")
                updated = await storage.adjust_player_balance(
                    "crashout test player",
                    -25,
                )

        self.assertEqual(balance, 500)
        self.assertEqual(updated, 475)

    async def test_local_store_round_trip_versions_and_room_lock(self) -> None:
        with patch.dict(os.environ, {"VERCEL": "0"}, clear=True):
            room = MatchSession()
            self.assertTrue(await storage.create_room(room))
            self.assertEqual(await storage.room_version(room.code), 1)

            async with storage.room_lock(room.code):
                stored = await storage.load_room(room.code)
                self.assertIsNotNone(stored)
                assert stored is not None
                stored.log.append("Saved from another request.")
                await storage.save_room(stored)

            restored = await storage.load_room(room.code)
            self.assertIsNotNone(restored)
            assert restored is not None
            self.assertIn("Saved from another request.", restored.log)
            self.assertEqual(await storage.room_version(room.code), 2)

    async def test_leaderboard_persists_to_local_store(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            local_store = LeaderboardStore(
                Path(temp_dir) / "leaderboard.sqlite3"
            )
            with (
                patch.dict(os.environ, {"VERCEL": "0"}, clear=True),
                patch.object(storage, "_local_leaderboard_store", local_store),
                patch.object(storage, "_redis_credentials", return_value=None),
            ):
                await storage.record_leaderboard_match(
                    [
                        {"name": "Ada", "won": True, "kills": 2, "damage": 125},
                        {"name": "Bex", "won": False, "kills": 1, "damage": 50},
                    ],
                    teams=False,
                    match_id="local-match",
                )
                await storage.record_leaderboard_match(
                    [
                        {"name": "Ada", "won": True, "kills": 2, "damage": 125},
                        {"name": "Bex", "won": False, "kills": 1, "damage": 50},
                    ],
                    teams=False,
                    match_id="local-match",
                )
                entries = await storage.get_leaderboard_entries("kills")

        self.assertEqual(entries[0]["name"], "Ada")
        self.assertEqual(entries[0]["solo_wins"], 1)
        self.assertEqual(entries[0]["solo_kills"], 2)

    async def test_leaderboard_uses_idempotent_redis_record_script(self) -> None:
        redis_command = AsyncMock(return_value=1)
        with (
            patch.object(storage, "_redis_credentials", return_value=("https://redis", "token")),
            patch.object(storage, "_redis_command", redis_command),
        ):
            await storage.record_leaderboard_match(
                [{"name": "Ada", "won": True, "kills": 2, "damage": 125}],
                teams=True,
                match_id="remote-match",
            )

        args = redis_command.await_args.args
        self.assertEqual(args[0], "EVAL")
        self.assertIn("SET", args[1])
        self.assertIn("team_wins", args)
        self.assertEqual(args[-1], 125)

    async def test_remote_leaderboard_sorts_combined_solo_and_team_stats(self) -> None:
        redis_command = AsyncMock(
            side_effect=[
                ["player:ada", "player:bex"],
                [
                    "name",
                    "Ada",
                    "solo_wins",
                    "2",
                    "team_wins",
                    "0",
                    "solo_kills",
                    "3",
                    "team_kills",
                    "0",
                    "solo_damage",
                    "100",
                    "team_damage",
                    "0",
                ],
                [
                    "name",
                    "Bex",
                    "solo_wins",
                    "0",
                    "team_wins",
                    "3",
                    "solo_kills",
                    "0",
                    "team_kills",
                    "4",
                    "solo_damage",
                    "0",
                    "team_damage",
                    "300",
                ],
            ]
        )
        with (
            patch.object(storage, "_redis_credentials", return_value=("https://redis", "token")),
            patch.object(storage, "_redis_command", redis_command),
        ):
            entries = await storage.get_leaderboard_entries("wins")

        self.assertEqual([entry["name"] for entry in entries], ["Bex", "Ada"])
        self.assertEqual(redis_command.await_count, 3)

    async def test_vercel_requires_redis_credentials(self) -> None:
        with patch.dict(os.environ, {"VERCEL": "1"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Redis database"):
                await storage.load_room("123456")

    async def test_remote_room_lock_releases_its_own_token(self) -> None:
        with (
            patch.object(
                storage,
                "_redis_credentials",
                return_value=("https://redis", "secret"),
            ),
            patch.object(
                storage,
                "_redis_command",
                new_callable=AsyncMock,
                side_effect=["OK", 1],
            ) as command,
        ):
            async with storage.room_lock("123456"):
                pass

        self.assertEqual(command.await_count, 2)
        self.assertEqual(command.await_args_list[0].args[0], "SET")
        self.assertEqual(command.await_args_list[1].args[:3], (
            "EVAL",
            storage._LOCK_RELEASE_SCRIPT,
            1,
        ))
        self.assertEqual(
            command.await_args_list[1].args[4],
            command.await_args_list[0].args[2],
        )


if __name__ == "__main__":
    unittest.main()
