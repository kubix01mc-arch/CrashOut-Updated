import unittest

import CrashOut_Resources as rules


class ShieldCardTests(unittest.TestCase):
    def test_crafted_shield_has_no_damage_or_healing(self) -> None:
        shield = rules.craft_card(1, 0, 100, [], shields=True)

        self.assertEqual((shield.damage, shield.heal), (0, 0))
        self.assertEqual(rules.effective_card_stats(shield), (0, 0))
        self.assertIn("no damage or healing", shield.effect.lower())
        self.assertEqual(shield.face_stats(), ("SHIELD", "block next hit"))

    def test_using_shield_does_not_heal_caster(self) -> None:
        shield = rules.craft_card(1, 0, 100, [], shields=True)
        caster = rules.Player("Caster", 400, 1000)
        target = rules.Player("Target", 500, 1000)

        rules.resolve_card(shield, [caster, target], 0, 1)

        self.assertEqual(caster.hp, 400)
        self.assertEqual(caster.shield_charges, 1)
        self.assertEqual(target.hp, 500)

    def test_piercing_card_deals_damage_through_shield(self) -> None:
        gun = rules.Card(
            id=1,
            name="Gun",
            damage=1000,
            heal=0,
            pierces_shield=True,
            no_cooldown=True,
        )
        caster = rules.Player("Caster", 500, 1000)
        target = rules.Player("Target", 500, 1000, shield_charges=1)

        rules.resolve_card(gun, [caster, target], 0, 1)

        self.assertEqual(target.hp, 0)
        self.assertEqual(target.shield_charges, 1)

    def test_no_cooldown_card_is_playable_after_use(self) -> None:
        gun = rules.Card(
            id=1,
            name="Gun",
            damage=1000,
            heal=0,
            no_cooldown=True,
        )
        player = rules.Player("Cheater", 1000, 1000, hand=[gun])

        rules.mark_card_played(player, gun)

        self.assertEqual(gun.cooldown_remaining, 0)
        self.assertFalse(rules.card_is_cooling(player, gun))
        self.assertEqual(player.playable_cards(), [gun])

    def test_piercing_flag_survives_deck_serialization(self) -> None:
        gun = rules.Card(
            id=1,
            name="Gun",
            damage=1000,
            heal=0,
            pierces_shield=True,
            no_cooldown=True,
        )

        restored = rules.card_from_dict(rules.card_to_dict(gun), 1)

        self.assertTrue(restored.pierces_shield)
        self.assertTrue(restored.no_cooldown)

    def test_legacy_shield_card_healing_is_removed_when_loaded(self) -> None:
        legacy = rules.card_from_dict(
            {
                "name": "Shield",
                "damage": 0,
                "heal": 50,
                "shields": True,
            },
            1,
        )

        self.assertEqual(legacy.heal, 0)
        self.assertEqual(rules.effective_card_stats(legacy), (0, 0))


if __name__ == "__main__":
    unittest.main()
