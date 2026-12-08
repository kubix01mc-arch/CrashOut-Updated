import unittest

import CrashOut_Resources as rules


class ReaperCardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.reaper = rules.Card(id=1, name="Reaper", damage=0, heal=0, reaper=True)
        self.caster = rules.Player("Caster", 1000, 1000)

    def test_reaper_applies_when_target_is_exactly_75_percent_of_caster_hp(self) -> None:
        target = rules.Player("Target", 750, 1000)

        logs = rules.resolve_card(self.reaper, [self.caster, target], 0, 1)

        self.assertEqual(len(target.reaper_marks), 1)
        self.assertIn("75% or less", self.reaper.effect)
        self.assertIn("marked by Reaper", " ".join(logs))

    def test_reaper_fails_when_target_is_above_75_percent_of_caster_hp(self) -> None:
        target = rules.Player("Target", 751, 1000)

        logs = rules.resolve_card(self.reaper, [self.caster, target], 0, 1)

        self.assertEqual(target.reaper_marks, [])
        self.assertIn("75% or less", " ".join(logs))


if __name__ == "__main__":
    unittest.main()
