import unittest
from types import SimpleNamespace
from unittest.mock import patch

import CrashOut_Resources as rules
import crash_out_window as ui


class RandomAllDeckTests(unittest.TestCase):
    def test_random_all_builds_a_complete_deck_for_every_local_player(self) -> None:
        settings = rules.MatchSettings(4, 500, 100, 5)
        generated = []
        roll_calls = []
        app = SimpleNamespace(
            settings=settings,
            crafting_player=1,
            crafted=[],
            all_player_decks=[],
            _randomized_bot_deck=None,
            player_names=[],
            team_assignments=[],
            team_display_names={},
            _craft_scale=None,
            game_mode="Standard",
        )

        def make_deck(*, vs_bot):
            deck_id = len(generated) + 1
            deck = [
                rules.Card(deck_id, f"Card {deck_id}", 0, 10),
                rules.make_mercy_card(settings.deck_size),
            ]
            generated.append(deck)
            return deck

        app._make_random_complete_deck = make_deck
        app._show_random_deck_roll = lambda *args, **kwargs: roll_calls.append(
            (args, kwargs)
        )
        app._collect_random_all_player_info = lambda: None

        ui.CrashOutApp._randomize_all_decks(app)

        self.assertEqual(len(app.all_player_decks), settings.player_count)
        self.assertTrue(
            all(
                len(deck) == 2 and deck[-1].heal_any
                for deck in app.all_player_decks
            )
        )
        self.assertEqual(len(roll_calls), 1)
        self.assertEqual(roll_calls[0][1]["title"], "RANDOM ALL DECKS")

    def test_random_deck_supports_small_configured_deck_sizes(self) -> None:
        app = SimpleNamespace()

        for deck_size in (3, 5, rules.DECK_SIZE):
            with self.subTest(deck_size=deck_size):
                deck = ui.CrashOutApp._make_random_crafted_deck(
                    app,
                    100,
                    vs_bot=False,
                    deck_size=deck_size,
                )

                self.assertEqual(len(deck), deck_size - 1)
                self.assertEqual(
                    rules.unique_card_total(deck),
                    min(rules.MAX_UNIQUE_CARDS_IN_DECK, deck_size - 1),
                )

    def test_random_bot_deck_is_used_when_starting_solo_match(self) -> None:
        randomized_bot_deck = [rules.Card(1, "Random bot card", 0, 10)]
        app = SimpleNamespace(
            settings=rules.MatchSettings(1, 500, 100, 3),
            game_mode="Standard",
            team_mode=False,
            _cheat_saved_hands={},
            _randomized_bot_deck=randomized_bot_deck,
            crafted=[rules.Card(1, "Player card", 0, 10)],
            starting_hp=500,
            player_names=[],
            pending_card=None,
            pending_target_idx=None,
            _borrows=[],
            _game_log=[],
            _match_started_at=None,
            _stop_match_timer=lambda: None,
            active=0,
            _start_player_roll=lambda _index: None,
        )
        app.players = []
        app._start_player_roll = lambda _index: None

        with (
            patch.object(ui, "play_sfx"),
            patch.object(ui, "start_bgm"),
        ):
            ui.CrashOutApp.start_match(app)

        self.assertEqual(app.players[1].hand[0].name, "Random bot card")
        self.assertIsNone(app._randomized_bot_deck)


if __name__ == "__main__":
    unittest.main()
