import os
import unittest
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
)
from server import storage
from server.session import MatchSession, Seat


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


class SharedStorageTests(unittest.IsolatedAsyncioTestCase):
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
