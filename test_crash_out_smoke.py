import unittest
from unittest.mock import patch

import CrashOut_Resources as rules
from server.session import MatchSession


class SmokeCardTests(unittest.TestCase):
    def test_smoke_always_marks_and_lasts_two_turns(self) -> None:
        smoke = rules.craft_card(1, 100, 100, [], smoke=True)
        caster = rules.Player("Caster", 500, 1000)
        target = rules.Player("Target", 500, 1000)
        players = [caster, target]

        with patch("CrashOut_Resources.random.random", return_value=0.99):
            logs = rules.resolve_card(smoke, players, 0, 1)
        self.assertEqual(target.smoke_turns, 2)
        self.assertIn("marked by Smoke for 2 turns", " ".join(logs))

        rules.tick_turn_cooldowns(players, 1)
        self.assertEqual(target.smoke_turns, 1)
        logs = rules.tick_turn_cooldowns(players, 1)
        self.assertEqual(target.smoke_turns, 0)
        self.assertIn("Smoke clears", " ".join(logs))

        with patch("CrashOut_Resources.random.random", return_value=0.99):
            logs = rules.resolve_card(smoke, players, 0, 1)
        self.assertEqual(target.smoke_turns, 2)
        self.assertIn("marked by Smoke", " ".join(logs))

    def test_smoke_makes_opponent_directed_attacks_miss_half_the_time(self) -> None:
        attack = rules.craft_card(1, 60, 100, [])
        caster = rules.Player("Smoked", 400, 1000, smoke_turns=2)
        target = rules.Player("Target", 500, 1000)
        players = [caster, target]

        with patch("CrashOut_Resources.random.random", return_value=0.49):
            logs = rules.resolve_play(attack, players, 0, 1, [])
        self.assertEqual(target.hp, 500)
        self.assertEqual(caster.hp, 440)
        self.assertIn("attack misses because of Smoke", " ".join(logs))

        caster.hp = 400
        with patch("CrashOut_Resources.random.random", return_value=0.50):
            logs = rules.resolve_play(attack, players, 0, 1, [])
        self.assertEqual(target.hp, 440)
        self.assertEqual(caster.hp, 440)
        self.assertFalse(any("misses because of Smoke" in line for line in logs))

    def test_smoke_miss_prevents_steal_as_well_as_damage(self) -> None:
        attack = rules.Card(
            id=1, name="Steal", damage=60, heal=0, steals=True
        )
        target_card = rules.Card(id=2, name="Target card", damage=50, heal=50)
        caster = rules.Player("Smoked", 500, 1000, smoke_turns=2)
        target = rules.Player("Target", 500, 1000, hand=[target_card])
        borrows: list[rules.ActiveBorrow] = []

        with patch("CrashOut_Resources.random.random", return_value=0.1):
            rules.resolve_play(attack, [caster, target], 0, 1, borrows)

        self.assertEqual(target.hp, 500)
        self.assertEqual(target.hand, [target_card])
        self.assertEqual(borrows, [])

    def test_smoke_cooldown_is_three_turns(self) -> None:
        smoke = rules.craft_card(1, 0, 100, [], smoke=True)
        player = rules.Player("Caster", 500, 1000, hand=[smoke])
        players = [player]

        self.assertEqual(rules.cooldown_turns_for(smoke), 3)
        rules.mark_card_played(player, smoke)
        rules.tick_turn_cooldowns(players, 0)
        self.assertEqual(smoke.cooldown_remaining, 3)
        for remaining in (2, 1, 0):
            self.assertTrue(rules.card_is_cooling(player, smoke))
            rules.tick_turn_cooldowns(players, 0)
            self.assertEqual(smoke.cooldown_remaining, remaining)
        self.assertFalse(rules.card_is_cooling(player, smoke))

    def test_smoke_is_unique_and_round_trips_in_deck_exports(self) -> None:
        smoke = rules.craft_card(1, 100, 100, [], smoke=True)
        decoded = rules.card_from_dict(rules.card_to_dict(smoke), 1)
        self.assertTrue(decoded.smoke)
        self.assertEqual(decoded.damage, 0)
        self.assertEqual(decoded.heal, 0)
        self.assertTrue(rules.is_protected_card(decoded))

        normal_cards = [
            rules.craft_card(card_id, 50, 100, [])
            for card_id in range(2, 10)
        ]
        payload = rules.build_deck_export(
            [smoke, *normal_cards], power_points=100
        )
        self.assertTrue(rules.validate_deck_export(payload)[0][0].smoke)
        payload["cards"][1] = rules.card_to_dict(smoke)
        with self.assertRaisesRegex(ValueError, "only have one Smoke card"):
            rules.validate_deck_export(payload)

    def test_online_smoke_crafting_and_resolution(self) -> None:
        session = MatchSession()
        caster_seat = session.join("Caster")
        session.join("Target")
        session.start_craft(session.host_token)
        smoke = session.craft_next(
            caster_seat.token, damage=100, smoke=True
        )
        self.assertFalse(session.view_for(caster_seat.token)["craft"]["can_smoke"])

        caster = rules.Player("Caster", 500, 1000, hand=[smoke])
        target = rules.Player("Target", 500, 1000)
        session.players = [caster, target]
        session.phase = "play"
        with patch("CrashOut_Resources.random.random", return_value=0.1):
            session._execute_play(smoke, 1)

        self.assertEqual(target.smoke_turns, 2)
        self.assertEqual(smoke.cooldown_remaining, 3)
        self.assertEqual(
            session.view_for(caster_seat.token)["players"][1]["smoked_turns"],
            2,
        )


if __name__ == "__main__":
    unittest.main()
