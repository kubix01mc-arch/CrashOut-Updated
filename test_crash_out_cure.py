import unittest

import CrashOut_Resources as rules


class CureCardTests(unittest.TestCase):
    def test_cure_does_not_remove_reaper_marks(self) -> None:
        reaper_mark = rules.ActiveReaper(source_idx=1, target_idx=0)
        caster = rules.Player("Caster", 500, 1000, reaper_marks=[reaper_mark])
        cure = rules.Card(id=1, name="Cure", damage=0, heal=0, cure=True)

        logs = rules.resolve_card(cure, [caster, rules.Player("Reaper", 500, 1000)], 0, 0)

        self.assertEqual(caster.reaper_marks, [reaper_mark])
        self.assertNotIn("Reaper", " ".join(logs))
        self.assertIn("does not remove Reaper marks", cure.effect)


if __name__ == "__main__":
    unittest.main()
