import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import CrashOut_Resources as rules
import crash_out_window as ui


class DeckInspectorTests(unittest.TestCase):
    def test_disabled_game_log_does_not_open_or_play_log_sound(self) -> None:
        app = SimpleNamespace(enable_game_log=False)

        with patch.object(ui, "play_sfx") as play_sfx:
            ui.CrashOutApp._show_log_overlay(app)

        play_sfx.assert_not_called()

    def test_overview_lists_each_players_cards_and_cooldowns(self) -> None:
        ready = rules.Card(id=1, name="Ready Card", damage=10, heal=0)
        cooling = rules.Card(
            id=2, name="Cooling Card", damage=20, heal=0, cooldown_remaining=2
        )
        frozen = rules.Card(id=3, name="Freeze Card", damage=0, heal=0, freeze=True)
        players = [
            rules.Player("Player One", 500, 1000, hand=[ready, cooling]),
            rules.Player(
                "Player Two",
                500,
                1000,
                hand=[frozen],
                freeze_cooldown_turns={frozen.id: 1},
            ),
            rules.Player("Player Three", 0, 1000),
        ]
        app = SimpleNamespace(players=players)

        overview = ui.CrashOutApp._player_deck_overview(app)

        self.assertIn("Player One", overview)
        self.assertIn("Ready Card", overview)
        self.assertIn("[READY]", overview)
        self.assertIn("Cooling Card", overview)
        self.assertIn("[COOLDOWN — 2 turns remaining]", overview)
        self.assertIn("Freeze Card", overview)
        self.assertIn("[COOLDOWN — 1 turn remaining]", overview)
        self.assertIn("Player Three — OUT", overview)
        self.assertIn("No cards in hand.", overview)


class SurrenderTests(unittest.TestCase):
    def test_surrender_kills_the_active_player_and_resolves_the_turn(self) -> None:
        players = [
            rules.Player("Player One", 500, 1000),
            rules.Player("Player Two", 450, 1000),
        ]
        app = SimpleNamespace(
            _screen="play",
            _busy=False,
            players=players,
            active=1,
            game_mode="Standard",
            team_mode=False,
            pending_card=object(),
            pending_target_idx=0,
            _cancel_bot_turn=Mock(),
            _hide_target_overlay=Mock(),
            _snapshot_hp=lambda: [player.hp for player in players],
            _record_new_deaths=Mock(),
            append_log=Mock(),
            _match_winner_name=lambda: ui.CrashOutApp._match_winner_name(app),
            show_game_over=Mock(),
            advance_turn=Mock(),
        )
        app.after_resolve = lambda: ui.CrashOutApp.after_resolve(app)

        with patch.object(ui.messagebox, "askyesno", return_value=True) as confirm:
            ui.CrashOutApp.surrender(app)

        confirm.assert_called_once()
        self.assertEqual(players[1].hp, 0)
        app._cancel_bot_turn.assert_called_once_with()
        app._hide_target_overlay.assert_called_once_with()
        app._record_new_deaths.assert_called_once_with([500, 450], "Surrender")
        app.append_log.assert_called_once_with("Player Two surrenders.")
        app.show_game_over.assert_called_once_with("Player One")
        app.advance_turn.assert_not_called()
        self.assertIsNone(app.pending_card)
        self.assertIsNone(app.pending_target_idx)

    def test_cancelled_surrender_keeps_the_active_player_alive(self) -> None:
        players = [rules.Player("Player One", 500, 1000)]
        app = SimpleNamespace(
            _screen="play",
            _busy=False,
            players=players,
            active=0,
            _cancel_bot_turn=Mock(),
            _hide_target_overlay=Mock(),
        )

        with patch.object(ui.messagebox, "askyesno", return_value=False):
            ui.CrashOutApp.surrender(app)

        self.assertEqual(players[0].hp, 500)
        app._cancel_bot_turn.assert_not_called()
        app._hide_target_overlay.assert_not_called()

    def test_cancelled_reset_keeps_game_state_unchanged(self) -> None:
        app = SimpleNamespace()
        with patch.object(ui.messagebox, "askyesno", return_value=False) as confirm:
            ui.CrashOutApp._reset_game(app)

        confirm.assert_called_once()
        self.assertEqual(vars(app), {})


class TeamHealingTests(unittest.TestCase):
    def test_shared_heal_ignores_damage_and_card_marks(self) -> None:
        card = rules.Card(
            id=1,
            name="Marked Medic",
            damage=80,
            heal=40,
            poisons=True,
            lava=True,
            reaper=True,
            vampire=True,
        )
        held_card = rules.Card(id=2, name="Held card", damage=10, heal=0)
        teammate = rules.Player("Teammate", 400, 1000, hand=[held_card])

        logs = rules.resolve_team_heal(card, teammate)

        self.assertEqual(teammate.hp, 440)
        self.assertEqual(teammate.poisons, [])
        self.assertEqual(teammate.reaper_marks, [])
        self.assertEqual(teammate.vampire_marks, [])
        self.assertFalse(held_card.lava_marked)
        self.assertTrue(any("damage and marks are ignored" in line for line in logs))

    def test_heal_is_halved_by_teammates_freeze(self) -> None:
        card = rules.Card(id=1, name="Medic", damage=50, heal=50)
        teammate = rules.Player("Frozen teammate", 400, 1000, freeze_skip_turns=2)

        rules.resolve_team_heal(card, teammate)

        self.assertEqual(teammate.hp, 425)


class StandardModePickerTests(unittest.TestCase):
    def test_teams_are_selected_under_standard_and_require_two_players(self) -> None:
        mode_var = Mock()
        mode_var.get.return_value = "1 — vs bot"
        app = SimpleNamespace(
            game_mode_var=SimpleNamespace(get=lambda: "Standard"),
            standard_mode_var=SimpleNamespace(get=lambda: "Teams"),
            _standard_mode_label=Mock(),
            _standard_mode_picker=Mock(),
            _player_count_picker=Mock(),
            mode_var=mode_var,
            _set_menu_text=Mock(),
            _setup_rules_text=lambda _size: "Standard rules",
            _setup_rules_label=None,
            deck_size_var=SimpleNamespace(get=lambda: 10),
            _setup_start_button=Mock(),
        )

        ui.CrashOutApp._on_game_mode_changed(app)

        values = app._player_count_picker.configure.call_args.kwargs["values"]
        self.assertEqual(app.game_mode, "Standard")
        self.assertTrue(app.team_mode)
        self.assertEqual(values[0], "2 players")
        mode_var.set.assert_called_once_with("2 players")
        app._standard_mode_label.grid.assert_called_once_with()
        app._standard_mode_picker.grid.assert_called_once_with()


class TeamModeTests(unittest.TestCase):
    def test_uneven_two_team_turns_alternate_teams(self) -> None:
        players = [rules.Player(f"Player {index}", 500, 1000) for index in range(3)]
        app = SimpleNamespace(
            players=players,
            active=0,
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue"],
            _team_last_active={"red": 0},
            _snapshot_hp=lambda: [player.hp for player in players],
            _record_new_deaths=lambda *_args: None,
            append_log=lambda _line: None,
            show_play=Mock(),
        )
        app._next_turn_index = lambda: ui.CrashOutApp._next_turn_index(app)

        with (
            patch.object(ui, "tick_reaper_marks", return_value=[]),
            patch.object(ui, "tick_poisons_on_turn_start", return_value=[]),
            patch.object(ui, "play_sfx"),
        ):
            order = [app.active]
            for _ in range(4):
                ui.CrashOutApp.advance_turn(app)
                order.append(app.active)

        self.assertEqual(order, [0, 2, 1, 2, 0])

    def test_single_player_teams_start_with_double_health(self) -> None:
        players = [
            rules.Player(f"Player {index}", 500, 1000)
            for index in range(4)
        ]
        app = SimpleNamespace(
            _cheat_saved_hands=set(),
            settings=rules.MatchSettings(4, 500, 100),
            game_mode="Standard",
            team_mode=True,
            team_assignments=["solo", "red", "red", "solo2"],
            player_names=[],
            all_player_decks=[[] for _ in players],
            _randomized_bot_deck=None,
            _borrows=[],
            _game_log=[],
            _stop_match_timer=lambda: None,
            _start_player_roll=lambda _active: None,
        )

        with (
            patch.object(ui, "make_players_from_mixed_decks", return_value=players),
            patch.object(ui.random, "choice", return_value=players[0]),
            patch.object(ui, "play_sfx"),
            patch.object(ui, "start_bgm"),
        ):
            ui.CrashOutApp.start_match(app)

        self.assertEqual([player.hp for player in players], [1000, 500, 500, 1000])
        self.assertEqual([player.max_hp for player in players], [2000, 1000, 1000, 2000])
        self.assertEqual(app._team_last_active, {"solo": 0})

    def test_mercy_can_target_every_living_player_in_team_mode(self) -> None:
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue", "blue"],
            active=0,
            players=[
                rules.Player("Player 1", 500, 1000),
                rules.Player("Player 2", 500, 1000),
                rules.Player("Player 3", 500, 1000),
                rules.Player("Player 4", 0, 1000),
            ],
        )
        mercy = rules.make_mercy_card(10)

        targets = ui.CrashOutApp._card_target_indices(app, mercy)

        self.assertCountEqual(targets, [0, 1, 2])
        self.assertEqual(
            ui.CrashOutApp._target_subtitle(app, mercy, 2), "heal target"
        )

    def test_players_with_matching_team_names_join_the_same_team(self) -> None:
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            settings=rules.MatchSettings(3, 500, 100, 10),
            team_assignments=[],
            team_display_names={},
        )
        completed = []

        with patch.object(ui.simpledialog, "askstring", return_value="  Red   Team "):
            ui.CrashOutApp._ask_player_team(app, 1, lambda: completed.append(True))
        with patch.object(ui.simpledialog, "askstring", return_value="red team"):
            ui.CrashOutApp._ask_player_team(app, 2, lambda: completed.append(True))

        self.assertEqual(app.team_assignments, ["red team", "red team"])
        self.assertEqual(app.team_display_names, {"red team": "Red Team"})
        self.assertEqual(completed, [True, True])

    def test_match_requires_two_distinct_teams(self) -> None:
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            settings=rules.MatchSettings(2, 500, 100, 10),
            team_assignments=["red"],
            team_display_names={"red": "Red"},
        )
        completed = []

        with (
            patch.object(
                ui.simpledialog, "askstring", side_effect=["RED", "Blue"]
            ),
            patch.object(ui.messagebox, "showerror") as showerror,
            patch.object(ui, "play_sfx"),
        ):
            ui.CrashOutApp._ask_player_team(
                app, 2, lambda: completed.append(True)
            )

        self.assertEqual(app.team_assignments, ["red", "blue"])
        self.assertEqual(completed, [True])
        showerror.assert_called_once()

    def test_healing_card_can_target_teammates_and_opponents(self) -> None:
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue", "blue"],
            active=0,
            players=[rules.Player(str(i), 500, 1000) for i in range(4)],
        )
        card = rules.Card(id=1, name="Hybrid", damage=50, heal=50)

        targets = ui.CrashOutApp._card_target_indices(app, card)

        self.assertCountEqual(targets, [1, 2, 3])

    def test_damage_only_card_cannot_target_teammates(self) -> None:
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue"],
            active=0,
            players=[rules.Player(str(i), 500, 1000) for i in range(3)],
        )
        card = rules.Card(id=1, name="Attack", damage=50, heal=0)

        targets = ui.CrashOutApp._card_target_indices(app, card)

        self.assertEqual(targets, [2])

    def test_healing_only_card_targets_self_and_teammates(self) -> None:
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue"],
            active=0,
            players=[rules.Player(str(i), 500, 1000) for i in range(3)],
        )
        card = rules.Card(id=1, name="Sanctuary", damage=0, heal=50)

        targets = ui.CrashOutApp._card_target_indices(app, card)

        self.assertEqual(targets, [0, 1])

    def test_cure_can_target_living_teammates(self) -> None:
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue", "red"],
            active=0,
            players=[
                rules.Player("Active", 500, 1000),
                rules.Player("Teammate", 500, 1000),
                rules.Player("Opponent", 500, 1000),
                rules.Player("Out teammate", 0, 1000),
            ],
        )
        cure = rules.Card(id=1, name="Cure", damage=0, heal=0, cure=True)

        targets = ui.CrashOutApp._card_target_indices(app, cure)

        self.assertEqual(targets, [0, 1])
        self.assertEqual(
            ui.CrashOutApp._target_subtitle(app, cure, 1), "cure teammate"
        )

    def test_target_chooser_still_shows_players_without_team_display_names(self) -> None:
        players = [rules.Player(str(i), 500, 1000) for i in range(3)]
        target_layout = Mock()
        app = SimpleNamespace(
            _overlay_host=object(),
            _target_buttons=[],
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "blue", "blue"],
            team_display_names={"red": "Red"},
            players=players,
            active=0,
            _hide_log_overlay=lambda: None,
            _hide_target_overlay=lambda: None,
            _raise_overlay_layer=lambda: None,
            after_idle=lambda _callback: None,
            _draw_target_dim=lambda _event=None: None,
            _layout_target_buttons=target_layout,
            _card_target_indices=lambda target_card: (
                ui.CrashOutApp._card_target_indices(app, target_card)
            ),
            _target_subtitle=lambda target_card, target_idx: (
                ui.CrashOutApp._target_subtitle(app, target_card, target_idx)
            ),
            _get_bot_photo=lambda _size: None,
        )
        card = rules.Card(id=1, name="Attack", damage=50, heal=0)
        frames = [Mock() for _ in range(3)]
        canvases = [Mock(), Mock()]
        canvases[1].create_window.return_value = 1
        canvases[1].bbox.return_value = (0, 0, 560, 220)

        with (
            patch.object(ui.tk, "Canvas", side_effect=canvases),
            patch.object(ui.tk, "Frame", side_effect=frames),
            patch.object(ui.tk, "Label"),
            patch.object(ui, "RoundedTargetButton") as target_button,
        ):
            ui.CrashOutApp._show_target_overlay(app, card)

        self.assertEqual(target_button.call_count, 2)
        self.assertEqual(
            [call.kwargs["team_name"] for call in target_button.call_args_list],
            ["blue", "blue"],
        )
        row_configure = next(
            call.args[1]
            for call in frames[2].bind.call_args_list
            if call.args[0] == "<Configure>"
        )
        row_configure(SimpleNamespace(height=220))
        target_layout.assert_called_once_with()

    def test_team_target_button_keeps_player_name_clear_of_bot_badge(self) -> None:
        button = SimpleNamespace(
            _size=100,
            _hover=False,
            team_name="Red",
            player=rules.Player("Player One", 500, 1000),
            subtitle="attack",
            _colors=lambda _hover: ("#000000", "#ffffff", "#ffffff"),
            delete=lambda *_args: None,
            create_text=Mock(),
            _draw_badge=Mock(),
        )

        with patch.object(ui, "_draw_card_frame"):
            ui.RoundedTargetButton._draw(button)

        name_call = next(
            call
            for call in button.create_text.call_args_list
            if call.kwargs.get("text") == button.player.name
        )
        badge_call = button._draw_badge.call_args
        badge_size = max(32, int(button._size * badge_call.kwargs["icon_scale"]))
        badge_size = (badge_size // 8) * 8

        self.assertLessEqual(
            name_call.args[1] + 7,
            badge_call.args[1] - badge_size // 2,
        )

    def test_playing_healing_card_on_teammate_only_applies_its_heal(self) -> None:
        card = rules.Card(id=1, name="Hybrid", damage=80, heal=40)
        player = rules.Player("Player 1", 500, 1000, hand=[card])
        teammate = rules.Player("Player 2", 300, 1000)
        opponent = rules.Player("Player 3", 500, 1000)
        logs = []
        app = SimpleNamespace(
            _busy=False,
            pending_card=card,
            players=[player, teammate, opponent],
            active=0,
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue"],
            _borrows=[],
            _hide_target_overlay=lambda: None,
            append_log=logs.append,
            _snapshot_hp=lambda: [p.hp for p in (player, teammate, opponent)],
            _record_new_deaths=lambda *_args: None,
            _award_survival_kills=Mock(),
            _show_hp_floaters=lambda _before: False,
            _complete_play=lambda **_kwargs: None,
        )

        with (
            patch.object(ui, "mark_card_played"),
            patch.object(ui, "play_card_play_sfx"),
            patch.object(ui, "play_sfx"),
        ):
            ui.CrashOutApp.confirm_play(app, 1)

        self.assertEqual(teammate.hp, 340)
        self.assertEqual(player.hp, 500)
        self.assertEqual(opponent.hp, 500)
        self.assertTrue(any("heal teammate only" in line for line in logs))

    def test_playing_cure_on_teammate_clears_only_their_effects(self) -> None:
        cure = rules.Card(id=1, name="Cure", damage=0, heal=0, cure=True)
        caster = rules.Player(
            "Caster", 500, 1000, poisons=[rules.ActivePoison(10, 2)]
        )
        marked_card = rules.Card(
            id=2, name="Marked", damage=10, heal=0, lava_marked=True
        )
        teammate = rules.Player(
            "Teammate",
            500,
            1000,
            hand=[marked_card],
            poisons=[rules.ActivePoison(10, 2)],
            vampire_marks=[rules.ActiveVampireMark(source_idx=2)],
        )
        opponent = rules.Player(
            "Opponent", 500, 1000, poisons=[rules.ActivePoison(10, 2)]
        )
        logs = []
        app = SimpleNamespace(
            _busy=False,
            pending_card=cure,
            players=[caster, teammate, opponent],
            active=0,
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue"],
            _borrows=[],
            _hide_target_overlay=lambda: None,
            append_log=logs.append,
            _snapshot_hp=lambda: [p.hp for p in (caster, teammate, opponent)],
            _record_new_deaths=lambda *_args: None,
            _award_survival_kills=Mock(),
            _show_hp_floaters=lambda _before: False,
            _complete_play=lambda **_kwargs: None,
        )

        with (
            patch.object(ui, "mark_card_played"),
            patch.object(ui, "play_card_play_sfx"),
            patch.object(ui, "play_sfx"),
        ):
            ui.CrashOutApp.confirm_play(app, 1)

        self.assertEqual(teammate.poisons, [])
        self.assertEqual(teammate.vampire_marks, [])
        self.assertFalse(marked_card.lava_marked)
        self.assertEqual(len(caster.poisons), 1)
        self.assertEqual(len(opponent.poisons), 1)
        self.assertTrue(any("Teammate's Cure" in line for line in logs))

    def test_team_wins_when_all_opponents_are_out(self) -> None:
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            team_assignments=["red", "red", "blue"],
            team_display_names={"red": "Red", "blue": "Blue"},
            players=[
                rules.Player("A1", 100, 1000),
                rules.Player("A2", 100, 1000),
                rules.Player("B1", 0, 1000),
            ],
        )

        winner = ui.CrashOutApp._match_winner_name(app)

        self.assertEqual(winner, "Red")

    def test_team_mode_supports_multiple_named_teams(self) -> None:
        assignments = ["red", "blue", "green", "gold", "purple"]
        players = [
            rules.Player(f"Player {index}", 0 if index < 4 else 100, 1000)
            for index in range(5)
        ]
        app = SimpleNamespace(
            game_mode="Standard",
            team_mode=True,
            team_assignments=assignments,
            team_display_names={team: team.title() for team in assignments},
            players=players,
        )

        winner = ui.CrashOutApp._match_winner_name(app)

        self.assertEqual(winner, "Purple")

    def test_large_target_lists_are_placed_in_scrollable_rows(self) -> None:
        class TargetRow:
            def winfo_width(self):
                return 560

            def winfo_height(self):
                return 220

            def configure(self, **kwargs):
                self.height = kwargs["height"]

        class TargetButton:
            def set_size(self, size):
                self.size = size

            def place(self, **kwargs):
                self.position = kwargs

        class TargetCanvas:
            def __init__(self):
                self.window_height = 220

            def itemconfigure(self, _window, *, height):
                self.window_height = height

            def configure(self, **_kwargs):
                pass

            def bbox(self, _tag):
                return (0, 0, 560, self.window_height)

        buttons = [TargetButton() for _ in range(21)]
        canvas = TargetCanvas()
        app = SimpleNamespace(
            _target_buttons=buttons,
            _target_row=TargetRow(),
            _target_canvas=canvas,
            _target_window=1,
        )

        ui.CrashOutApp._layout_target_buttons(app)

        self.assertTrue(all(hasattr(button, "position") for button in buttons))
        self.assertGreater(app._target_row.height, 220)
        self.assertEqual(canvas.window_height, app._target_row.height)

    def test_team_hud_has_extra_room_for_team_name_above_player_name(self) -> None:
        player = rules.Player("Player 1", 500, 1000)

        _, standard_height = ui._hud_chip_size(player)
        _, team_height = ui._hud_chip_size(player, show_team_name=True)

        self.assertGreater(team_height, standard_height)


if __name__ == "__main__":
    unittest.main()
