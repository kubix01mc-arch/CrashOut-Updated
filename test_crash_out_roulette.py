import unittest
from unittest.mock import patch

import CrashOut_Resources as rules


class RouletteCardTests(unittest.TestCase):
    def make_roulette(self) -> rules.Card:
        return rules.Card(
            id=1,
            name="Roulette",
            damage=0,
            heal=0,
            no_cooldown=True,
            roulette=True,
        )

    def test_success_kills_random_living_opponent_through_shield_and_cheats(self) -> None:
        caster = rules.Player("Caster", 500, 1000, cheats_enabled=True)
        dead = rules.Player("Dead", 0, 1000)
        victim = rules.Player("Victim", 300, 1000, shield_charges=1, cheats_enabled=True)
        players = [caster, dead, victim]

        with (
            patch.object(rules.random, "random", return_value=0),
            patch.object(rules.random, "choice", return_value=2) as choose_target,
        ):
            logs = rules.resolve_card(self.make_roulette(), players, 0, 0)

        choose_target.assert_called_once_with([2])
        self.assertTrue(caster.alive)
        self.assertFalse(victim.alive)
        self.assertEqual(victim.shield_charges, 1)
        self.assertTrue(any("Roulette eliminates Victim" in line for line in logs))

    def test_failed_roll_does_not_kill_anyone(self) -> None:
        players = [
            rules.Player("Caster", 500, 1000, cheats_enabled=True),
            rules.Player("Opponent", 300, 1000),
        ]

        with patch.object(rules.random, "random", return_value=0.9):
            logs = rules.resolve_card(self.make_roulette(), players, 0, 0)

        self.assertTrue(all(player.alive for player in players))
        self.assertTrue(any("but survives" in line for line in logs))

    def test_roulette_is_unavailable_without_cheats(self) -> None:
        players = [
            rules.Player("Caster", 500, 1000),
            rules.Player("Opponent", 300, 1000),
        ]

        logs = rules.resolve_card(self.make_roulette(), players, 0, 0)

        self.assertTrue(all(player.alive for player in players))
        self.assertIn("Roulette is only available while cheats are enabled.", logs)

    def test_roulette_cannot_be_imported_in_a_regular_deck(self) -> None:
        payload = {
            "format": rules.DECK_FILE_FORMAT,
            "power_points": rules.DEFAULT_POWER_POINTS,
            "cards": [{"name": "Roulette", "roulette": True}],
        }

        with self.assertRaisesRegex(ValueError, "only available while cheats"):
            rules.validate_deck_export(payload)


if __name__ == "__main__":
    unittest.main()
