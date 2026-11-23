import unittest

import crash_out_window as ui


class PlayerRollTimingTests(unittest.TestCase):
    def test_roll_is_capped_to_five_seconds_including_reveal(self) -> None:
        for player_count in (1, 2, 6, 100, 1000):
            with self.subTest(player_count=player_count):
                steps = ui.player_roll_step_count(player_count)
                self.assertLessEqual(steps, ui.PLAYER_ROLL_MAX_STEPS)
                now = 0.0
                for step in range(steps):
                    delay_ms = ui.player_roll_frame_delay_ms(
                        0.0, step, steps, now
                    )
                    now += delay_ms / 1000

                self.assertLessEqual(
                    now + ui.PLAYER_ROLL_REVEAL_MS / 1000,
                    (
                        ui.PLAYER_ROLL_DURATION_MS
                        + ui.PLAYER_ROLL_REVEAL_MS
                        + 1
                    )
                    / 1000,
                )

    def test_roll_step_count_stays_fixed_for_large_matches(self) -> None:
        self.assertEqual(
            ui.player_roll_step_count(1000),
            ui.player_roll_step_count(100),
        )


if __name__ == "__main__":
    unittest.main()
