import unittest

import CrashOut_Resources as rules
import crash_out_window as ui


class PlayerStatusIconTests(unittest.TestCase):
    def test_all_active_statuses_are_returned_together(self) -> None:
        marked_card = rules.Card(
            id=1,
            name="Marked",
            damage=1,
            heal=0,
            lava_marked=True,
        )
        player = rules.Player(
            "Player",
            500,
            1000,
            hand=[marked_card],
            shield_charges=1,
            poisons=[rules.ActivePoison(damage_per_tick=10, turns_left=2)],
            reaper_marks=[rules.ActiveReaper(source_idx=1, target_idx=0)],
            vampire_marks=[rules.ActiveVampireMark(source_idx=1)],
            freeze_skip_turns=1,
            stun_turns=1,
            smoke_turns=1,
        )

        self.assertEqual(
            ui._player_statuses(player),
            (
                "stunned",
                "frozen",
                "smoke",
                "shield",
                "lava",
                "poison",
                "reaper",
                "vampire",
            ),
        )

    def test_badges_show_stack_counts_and_reaper_turns_remaining(self) -> None:
        player = rules.Player(
            "Player",
            500,
            1000,
            hand=[
                rules.Card(1, "Marked 1", 1, 0, lava_marked=True),
                rules.Card(2, "Marked 2", 1, 0, lava_marked=True),
            ],
            shield_charges=2,
            poisons=[
                rules.ActivePoison(damage_per_tick=10, turns_left=2),
                rules.ActivePoison(damage_per_tick=5, turns_left=1),
            ],
            reaper_marks=[
                rules.ActiveReaper(source_idx=1, target_idx=0, turns_left=4),
                rules.ActiveReaper(source_idx=2, target_idx=0, turns_left=2),
            ],
            vampire_marks=[
                rules.ActiveVampireMark(source_idx=1),
                rules.ActiveVampireMark(source_idx=2),
            ],
            stun_turns=3,
            smoke_turns=2,
        )

        self.assertEqual(ui._status_badge_count(player, "stunned"), 3)
        self.assertEqual(ui._status_badge_count(player, "smoke"), 2)
        self.assertEqual(ui._status_badge_count(player, "shield"), 2)
        self.assertEqual(ui._status_badge_count(player, "lava"), 2)
        self.assertEqual(ui._status_badge_count(player, "poison"), 2)
        self.assertEqual(ui._status_badge_count(player, "reaper"), 2)
        self.assertEqual(ui._status_badge_count(player, "vampire"), 2)


if __name__ == "__main__":
    unittest.main()
