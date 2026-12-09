import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import CrashOut_Resources as rules
from crash_out_survival_draft import SurvivalDraftStore
from crash_out_window import CrashOutApp, SURVIVAL_DRAFT_MODE


class SurvivalDraftStoreTests(unittest.TestCase):
    def test_new_and_existing_names_keep_persistent_balances_case_insensitively(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "survival.sqlite3"
            store = SurvivalDraftStore(path)

            self.assertEqual(store.get_or_create_balance("Player One"), 500)
            self.assertEqual(store.adjust_balance("Player One", -125), 375)

            reopened = SurvivalDraftStore(path)
            self.assertEqual(reopened.get_or_create_balance("PLAYER ONE"), 375)
            self.assertEqual(reopened.adjust_balance("player one", 50), 425)

    def test_rejects_empty_names_and_negative_balances(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = SurvivalDraftStore(Path(directory) / "survival.sqlite3")

            with self.assertRaises(ValueError):
                store.get_or_create_balance("  ")
            with self.assertRaises(ValueError):
                store.set_balance("Player", -1)
            with self.assertRaises(ValueError):
                store.adjust_balance("Player", -501)


class SurvivalDraftWorkflowTests(unittest.TestCase):
    @staticmethod
    def _app(**state: object) -> CrashOutApp:
        app = CrashOutApp.__new__(CrashOutApp)
        app.__dict__.update(
            game_mode=SURVIVAL_DRAFT_MODE,
            _game_log=[],
            log=None,
            **state,
        )
        return app

    def test_bid_reserves_enough_for_the_player_to_finish_their_deck(self) -> None:
        player = rules.Player(
            "Alice",
            100,
            200,
            hand=[rules.Card(1, "First", 1, 0), rules.Card(2, "Second", 1, 0)],
            jelly_beans=10,
        )
        app = self._app(players=[player], _survival_cards_to_buy=5)

        self.assertEqual(app._survival_max_bid(0), 8)

    def test_auction_winner_receives_card_and_balance_is_persisted(self) -> None:
        card = rules.Card(8, "Draft Card", 12, 3)
        player = rules.Player("Alice", 100, 200, jelly_beans=500)
        store = Mock()
        store.adjust_balance.return_value = 475
        app = self._app(
            players=[player],
            _survival_store=store,
            _survival_high_bid=25,
            _survival_high_bidder=0,
            _survival_offer_card=card,
            _survival_balances={"alice": 500},
        )

        self.assertTrue(app._resolve_survival_auction_lot())

        store.adjust_balance.assert_called_once_with("Alice", -25)
        self.assertEqual(player.jelly_beans, 475)
        self.assertEqual([(held.id, held.name) for held in player.hand], [(1, "Draft Card")])

    def test_kill_reward_is_only_paid_once_per_player(self) -> None:
        players = [
            rules.Player("Alice", 100, 200, jelly_beans=500),
            rules.Player("Bob", 0, 200, jelly_beans=500),
        ]
        store = Mock()
        store.adjust_balance.return_value = 550
        app = self._app(
            players=players,
            _survival_store=store,
            _survival_balances={"alice": 500, "bob": 500},
            _survival_kill_awarded=set(),
        )

        app._award_survival_kill(0, 1)
        app._award_survival_kill(0, 1)

        store.adjust_balance.assert_called_once_with("Alice", 50)
        self.assertEqual(players[0].jelly_beans, 550)

    def test_match_win_reward_is_only_paid_once(self) -> None:
        winner = rules.Player("Alice", 100, 200, jelly_beans=500)
        store = Mock()
        store.adjust_balance.return_value = 600
        app = self._app(
            players=[winner],
            _survival_store=store,
            _survival_balances={"alice": 500},
            _survival_match_awarded=False,
        )

        app._award_survival_match_win("Alice")
        app._award_survival_match_win("Alice")

        store.adjust_balance.assert_called_once_with("Alice", 100)
        self.assertEqual(winner.jelly_beans, 600)

    def test_passing_removes_player_from_this_auction_only(self) -> None:
        players = [
            rules.Player("Alice", 100, 200, jelly_beans=500),
            rules.Player("Bob", 100, 200, jelly_beans=500),
        ]
        next_screen = Mock()
        app = self._app(
            players=players,
            _survival_current_bidder=0,
            _survival_bid_candidates={0, 1},
            _survival_passed=set(),
            _survival_last_bidder=-1,
            _show_survival_auction=next_screen,
        )

        app._pass_survival_bid()

        self.assertEqual(app._survival_bid_candidates, {1})
        self.assertEqual(app._survival_passed, {0})
        self.assertEqual(players[0].hand, [])
        next_screen.assert_called_once_with()

    def test_completed_decks_receive_a_free_mercy_card(self) -> None:
        players = [
            rules.Player(
                "Alice",
                100,
                200,
                hand=[
                    rules.Card(1, "First", 10, 0),
                    rules.Card(2, "Second", 0, 10),
                ],
            ),
            rules.Player(
                "Bob",
                100,
                200,
                hand=[
                    rules.Card(1, "First", 10, 0),
                    rules.Card(2, "Second", 0, 10),
                ],
            ),
        ]
        start_match = Mock()
        app = self._app(
            settings=rules.MatchSettings(2, 100, 100, 3),
            players=players,
            start_match=start_match,
            _survival_offer_card=rules.Card(1, "Offer", 1, 0),
        )

        app._finish_survival_draft()

        self.assertTrue(all(player.hand[-1].heal_any for player in players))
        self.assertTrue(all(len(player.hand) == 3 for player in players))
        start_match.assert_called_once_with()

    def test_trade_commits_only_on_acceptance_and_consumes_turn_once(self) -> None:
        offered = rules.Card(1, "Offered", 5, 2)
        requested = rules.Card(1, "Requested", 2, 5)
        players = [
            rules.Player("Alice", 100, 200, hand=[offered]),
            rules.Player("Bob", 100, 200, hand=[requested]),
        ]
        finish_turn = Mock()
        app = self._app(
            players=players,
            _survival_trade_offer=(0, 1, 1, 1),
            after_resolve=finish_turn,
        )

        app._accept_survival_trade()

        self.assertEqual(players[0].hand[0].name, "Requested")
        self.assertEqual(players[1].hand[0].name, "Offered")
        finish_turn.assert_called_once_with()

    def test_rejected_trade_leaves_both_hands_unchanged(self) -> None:
        offered = rules.Card(1, "Offered", 5, 2)
        requested = rules.Card(1, "Requested", 2, 5)
        players = [
            rules.Player("Alice", 100, 200, hand=[offered]),
            rules.Player("Bob", 100, 200, hand=[requested]),
        ]
        finish_turn = Mock()
        app = self._app(
            players=players,
            _survival_trade_offer=(0, 1, 1, 1),
            after_resolve=finish_turn,
        )

        app._reject_survival_trade()

        self.assertEqual(players[0].hand, [offered])
        self.assertEqual(players[1].hand, [requested])
        finish_turn.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
