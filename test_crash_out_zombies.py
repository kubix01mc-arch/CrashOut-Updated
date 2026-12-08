import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import CrashOut_Resources as rules
import crash_out_window as ui


class ZombiesModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.players = [
            rules.Player("Player 1", 500, 1000),
            rules.Player("Player 2", 500, 1000),
            rules.Player("Zombie 1", 500, 500),
            rules.Player("Zombie 2", 500, 500),
        ]
        self.app = SimpleNamespace(
            game_mode=ui.ZOMBIES_MODE,
            players=self.players,
            active=0,
            _zombie_human_count=2,
            _zombie_indices={2, 3},
            _zombie_wave=1,
        )

    def test_damage_targets_living_zombies_and_healing_targets_players(self) -> None:
        self.players[3].hp = 0
        damage_card = rules.Card(id=1, name="Strike", damage=100, heal=0)
        heal_card = rules.Card(
            id=2,
            name="Mercy",
            damage=0,
            heal=50,
            heal_any=True,
        )

        self.assertEqual(
            ui.CrashOutApp._card_target_indices(self.app, damage_card),
            [2],
        )
        self.assertEqual(
            ui.CrashOutApp._card_target_indices(self.app, heal_card),
            [0, 1],
        )

    def test_round_attacks_each_living_zombie_for_50_damage(self) -> None:
        self.app.append_log = Mock()
        self.app._snapshot_hp = lambda: [player.hp for player in self.players]
        self.app._record_new_deaths = Mock()

        with patch.object(ui.random, "choice", return_value=1):
            ui.CrashOutApp._run_zombie_round(self.app)

        self.assertEqual(self.players[0].hp, 500)
        self.assertEqual(self.players[1].hp, 400)
        self.assertEqual(self.players[2].hp, 500)
        self.assertEqual(self.players[3].hp, 500)

    def test_zombie_damage_increases_by_10_each_wave(self) -> None:
        self.app._zombie_wave = 2
        self.app.append_log = Mock()
        self.app._snapshot_hp = lambda: [player.hp for player in self.players]
        self.app._record_new_deaths = Mock()

        with patch.object(ui.random, "choice", return_value=1):
            ui.CrashOutApp._run_zombie_round(self.app)

        self.assertEqual(self.players[1].hp, 380)

    def test_cleared_horde_ends_wave_not_the_match(self) -> None:
        self.players[2].hp = 0
        self.players[3].hp = 0

        self.assertIsNone(ui.CrashOutApp._match_winner_name(self.app))
        self.assertTrue(ui.CrashOutApp._zombie_wave_is_cleared(self.app))

    def test_clearing_wave_pauses_until_next_wave_is_started(self) -> None:
        app = SimpleNamespace(
            game_mode=ui.ZOMBIES_MODE,
            active=0,
            players=self.players,
            _zombie_round_acted=set(),
            _party_duel_active=False,
            _match_winner_name=Mock(return_value=None),
            _zombie_wave_is_cleared=Mock(return_value=True),
            _zombie_wave=1,
            _zombie_wave_waiting=False,
            show_play=Mock(),
            advance_turn=Mock(),
        )

        ui.CrashOutApp.after_resolve(app)

        self.assertTrue(app._zombie_wave_waiting)
        app.show_play.assert_called_once_with("Wave 1 cleared!")
        app.advance_turn.assert_not_called()

    def test_turn_loop_stays_paused_while_waiting_for_next_wave(self) -> None:
        app = SimpleNamespace(
            game_mode=ui.ZOMBIES_MODE,
            _zombie_wave_waiting=True,
            _zombie_wave=2,
            show_play=Mock(),
        )

        ui.CrashOutApp.advance_turn(app)

        app.show_play.assert_called_once_with("Wave 2 cleared!")

    def test_zombies_win_when_all_players_are_eliminated(self) -> None:
        self.players[0].hp = 0
        self.players[1].hp = 0

        self.assertEqual(ui.CrashOutApp._match_winner_name(self.app), "Zombies")

    def test_zombie_health_scales_with_wave_number(self) -> None:
        self.app._zombie_human_count = 2
        self.app._zombies_spawned = 0
        self.app._hud_bar = None
        self.app._hud_chips = []
        self.app.append_log = Mock()

        ui.CrashOutApp._spawn_zombie(self.app)

        zombie = self.players[-1]
        self.assertEqual(zombie.name, "Zombie 1")
        self.assertEqual(zombie.hp, 500)
        self.assertEqual(zombie.max_hp, 500)
        self.assertEqual(self.app._zombie_indices, {2, 3, 4})

        self.app._zombie_wave = 2
        ui.CrashOutApp._spawn_zombie(self.app)
        next_zombie = self.players[-1]
        self.assertEqual(next_zombie.hp, 550)
        self.assertEqual(next_zombie.max_hp, 550)
        self.assertEqual(self.app._zombie_indices, {2, 3, 4, 5})

    def test_starting_next_wave_replaces_horde_with_wave_sized_group(self) -> None:
        self.app._zombies_spawned = 1
        self.app._zombie_wave = 1
        self.app._zombie_wave_waiting = True
        self.app._zombie_human_count = 2
        self.app._death_causes = {}
        self.app._hud_chips = [Mock() for _ in self.players]
        old_zombie_chips = self.app._hud_chips[2:]
        self.app.append_log = Mock()
        self.app._hud_bar = None
        self.app._zombie_round_acted = {0, 1}
        self.app.advance_turn = Mock()
        self.app._spawn_zombie = lambda: ui.CrashOutApp._spawn_zombie(self.app)

        ui.CrashOutApp._start_next_zombie_wave(self.app)

        self.assertEqual(self.app._zombie_wave, 2)
        self.assertEqual(self.app._zombies_spawned, 3)
        self.assertEqual(len(self.players), 4)
        self.assertEqual(self.players[-1].hp, 550)
        self.assertEqual(self.app._zombie_indices, {2, 3})
        self.assertEqual(len(self.app._hud_chips), 2)
        for chip in old_zombie_chips:
            chip.destroy.assert_called_once_with()
        self.assertFalse(self.app._zombie_wave_waiting)
        self.assertEqual(self.app._zombie_round_acted, set())
        self.app.advance_turn.assert_called_once_with()

        self.app._zombie_wave_waiting = True
        ui.CrashOutApp._start_next_zombie_wave(self.app)

        self.assertEqual(self.app._zombie_wave, 3)
        self.assertEqual(len(self.players), 5)
        self.assertEqual(len(self.app._zombie_indices), 3)

    def test_wave_does_not_start_automatically_after_a_round(self) -> None:
        app = SimpleNamespace(
            game_mode=ui.ZOMBIES_MODE,
            _match_winner_name=Mock(return_value=None),
            _zombie_round_ready=Mock(return_value=False),
            _zombie_wave_waiting=False,
            _zombie_wave_is_cleared=Mock(return_value=False),
            _zombie_round_acted=set(),
            _run_zombie_round=Mock(),
            _next_turn_index=Mock(return_value=None),
            _party_duel_active=False,
            show_game_over=Mock(),
        )

        ui.CrashOutApp.advance_turn(app)
        app._zombie_wave_is_cleared.assert_not_called()

        app._zombie_round_ready.return_value = True
        ui.CrashOutApp.advance_turn(app)

        app._run_zombie_round.assert_called_once_with()
        app._zombie_wave_is_cleared.assert_called_once_with()

    def test_round_is_ready_after_each_living_player_acts(self) -> None:
        self.app._zombie_round_acted = {0}
        self.assertFalse(ui.CrashOutApp._zombie_round_ready(self.app))

        self.app._zombie_round_acted.add(1)
        self.assertTrue(ui.CrashOutApp._zombie_round_ready(self.app))

    def test_mode_picker_allows_solo_zombies_without_a_bot(self) -> None:
        mode_var = Mock()
        mode_var.get.return_value = "1 — vs bot"
        app = SimpleNamespace(
            game_mode_var=SimpleNamespace(get=lambda: ui.ZOMBIES_MODE),
            _player_count_picker=Mock(),
            mode_var=mode_var,
            _party_setup_widgets=[],
            _set_menu_text=Mock(),
            _setup_rules_label=None,
            deck_size_var=SimpleNamespace(get=lambda: 10),
            _setup_start_button=Mock(),
        )

        ui.CrashOutApp._on_game_mode_changed(app)

        self.assertEqual(
            app._player_count_picker.configure.call_args_list[0].kwargs["values"][0],
            "1 player",
        )
        mode_var.set.assert_called_once_with("1 player")
    def test_zombies_setup_no_longer_requires_a_spawn_interval(self) -> None:
        app = SimpleNamespace(
            game_mode_var=SimpleNamespace(get=lambda: ui.ZOMBIES_MODE),
            hp_var=SimpleNamespace(get=lambda: "500"),
            pp_var=SimpleNamespace(get=lambda: "100"),
            deck_size_var=SimpleNamespace(get=lambda: 10),
            mode_var=SimpleNamespace(get=lambda: "1 player"),
            game_log_var=SimpleNamespace(get=lambda: True),
            deck_inspector_var=SimpleNamespace(get=lambda: False),
            show_craft=Mock(),
        )

        with patch.object(ui, "play_sfx"):
            ui.CrashOutApp.begin_card_lab(app)

        app.show_craft.assert_called_once_with()

    def test_timer_does_not_spawn_zombies(self) -> None:
        timer_label = Mock()
        timer_label.winfo_exists.return_value = True
        app = SimpleNamespace(
            _match_started_at=100.0,
            _match_timer_label=timer_label,
            _spawn_zombie=Mock(),
            _update_match_timer=Mock(),
            game_mode=ui.ZOMBIES_MODE,
            after=Mock(),
        )

        with patch.object(ui.time, "monotonic", return_value=221.0):
            ui.CrashOutApp._update_match_timer(app)

        app._spawn_zombie.assert_not_called()
        timer_label.configure.assert_called_once_with(text="Time: 02:01")
        app.after.assert_called_once_with(250, app._update_match_timer)

    def test_single_player_zombies_mode_does_not_create_a_bot(self) -> None:
        survivor = rules.Player("player-1", 500, 1000)
        deck = [rules.Card(1, "Strike", 100, 0)]
        app = SimpleNamespace(
            settings=rules.MatchSettings(1, 500, 100, 10),
            game_mode=ui.ZOMBIES_MODE,
            players=[],
            _cheat_saved_hands={},
            all_player_decks=[deck],
            player_names=["Survivor"],
            team_assignments=[],
            team_display_names={},
            _zombie_human_count=0,
            _zombie_indices=set(),
            _zombies_spawned=0,
            _zombie_wave=0,
            _zombie_round_acted=set(),
            _match_kills=[],
            _match_damage=[],
            _leaderboard_pending=False,
            active=0,
            _team_last_active={},
            pending_card=None,
            pending_target_idx=None,
            _borrows=[],
            _game_log=[],
            _match_started_at=None,
            _spawn_zombie=Mock(),
            _stop_match_timer=Mock(),
            _start_player_roll=Mock(),
        )

        with (
            patch.object(
                ui,
                "make_players_from_mixed_decks",
                return_value=[survivor],
            ) as make_players,
            patch.object(ui, "make_solo_players") as make_solo_players,
            patch.object(ui, "play_sfx"),
            patch.object(ui, "start_bgm"),
        ):
            ui.CrashOutApp.start_match(app)

        make_players.assert_called_once_with([deck], 500)
        make_solo_players.assert_not_called()
        self.assertEqual(app.players, [survivor])
        self.assertEqual(app._zombie_human_count, 1)
        self.assertEqual(app._zombie_wave, 1)
        app._spawn_zombie.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
