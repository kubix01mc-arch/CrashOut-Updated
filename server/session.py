"""Authoritative match session for browser / LAN Crash Out."""

from __future__ import annotations

import copy
import json
import random
import secrets
import string
import time
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any

from CrashOut_Resources import (
    BOT_NAME,
    DECK_SIZE,
    DECK_SIZE_MAX,
    DECK_SIZE_MIN,
    DEFAULT_POWER_POINTS,
    DEFAULT_STARTING_HP,
    FIFTH_CARD_HEAL,
    HP_MAX,
    HP_MIN,
    MAX_UNIQUE_CARDS_IN_DECK,
    PLAYER_COUNT_MAX,
    PP_MAX,
    PP_MIN,
    STEAL_PP_COST,
    UNIQUE_CARD_FIELDS,
    CASEOH_CHARACTER,
    JUPITER_CHARACTERS,
    KREEKCRAFT_CHARACTER,
    OALGO_CHARACTER,
    SPEED_CHARACTER,
    ActiveBorrow,
    ActivePoison,
    ActiveReaper,
    ActiveVampireMark,
    Card,
    FreezeSource,
    MatchSettings,
    Player,
    allows_duplicate_archetypes,
    apply_damage,
    apply_heal,
    build_deck_export,
    bot_choose_play,
    can_add_heavy_hit_card,
    can_add_poison_card,
    can_add_shield_card,
    can_add_steal_card,
    can_add_vampire_card,
    card_is_cooling,
    card_to_dict,
    check_winner,
    clamp_deck_size,
    craft_card,
    effective_card_stats,
    make_bot_deck,
    make_random_crafted_deck,
    make_mercy_card,
    make_players_from_mixed_decks,
    make_solo_players,
    mark_card_played,
    next_alive_index,
    resolve_play,
    resolve_team_heal,
    return_expired_borrows,
    stat_budget,
    tick_poisons_on_turn_start,
    tick_reaper_marks,
    tick_freeze_on_turn_end,
    tick_turn_cooldowns,
    unique_card_total,
    validate_deck_export,
)

STANDARD_MODE = "Standard"
SURVIVAL_DRAFT_MODE = "Survival Draft"
ZOMBIE_TOWER_MODE = "Zombie Tower"
GAME_MODES = (STANDARD_MODE, SURVIVAL_DRAFT_MODE, ZOMBIE_TOWER_MODE)
ZOMBIE_BASE_HEALTH = 500
ZOMBIE_HEALTH_PER_FLOOR = 50
ZOMBIE_BASE_ATTACK_DAMAGE = 50
ZOMBIE_DAMAGE_PER_FLOOR = 10


def _room_code(n: int = 6) -> str:
    return "".join(secrets.choice(string.digits) for _ in range(n))


def _token() -> str:
    return secrets.token_urlsafe(16)


def _public_card(card: Card, *, cooling: bool = False) -> dict[str, Any]:
    data = card_to_dict(card)
    data["id"] = card.id
    data["cooldown_remaining"] = int(card.cooldown_remaining)
    data["cooling"] = cooling
    data["borrowed"] = bool(card.is_borrowed)
    data["effect"] = card.effect
    dmg = int(card.damage)
    heal = int(card.heal)
    if card.heavy_hit:
        from CrashOut_Resources import effective_card_stats

        dmg, heal = effective_card_stats(card)
    data["display_damage"] = dmg
    data["display_heal"] = heal
    return data


@dataclass
class Seat:
    seat: int
    name: str
    token: str
    ready: bool = False
    deck: list[Card] = field(default_factory=list)
    team_name: str = ""


@dataclass
class MatchSession:
    code: str = field(default_factory=_room_code)
    host_token: str = field(default_factory=_token)
    phase: str = "lobby"  # lobby | craft | play | game_over
    game_mode: str = STANDARD_MODE
    team_mode: bool = False
    settings: MatchSettings = field(
        default_factory=lambda: MatchSettings(
            player_count=2,
            starting_hp=DEFAULT_STARTING_HP,
            power_points=DEFAULT_POWER_POINTS,
            deck_size=DECK_SIZE,
        )
    )
    seats: dict[int, Seat] = field(default_factory=dict)
    players: list[Player] = field(default_factory=list)
    active: int = 0
    borrows: list[ActiveBorrow] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    winner_name: str | None = None
    pending_card_id: int | None = None
    randomized_bot_deck: list[Card] | None = None
    match_started_at: float | None = None
    team_assignments: list[str] = field(default_factory=list)
    team_display_names: dict[str, str] = field(default_factory=dict)
    team_last_active: dict[str, int] = field(default_factory=dict)
    zombie_human_count: int = 0
    zombie_indices: set[int] = field(default_factory=set)
    zombies_spawned: int = 0
    zombie_floor: int = 0
    zombie_floor_waiting: bool = False
    zombie_round_acted: set[int] = field(default_factory=set)
    survival_cards_to_buy: int = 0
    survival_offer_card: Card | None = None
    survival_high_bid: int = 0
    survival_high_bidder: int | None = None
    survival_bid_candidates: set[int] = field(default_factory=set)
    survival_last_bidder: int = -1
    survival_current_bidder: int | None = None
    survival_kill_awarded: set[int] = field(default_factory=set)
    survival_match_awarded: bool = False
    survival_balance_changes: dict[str, int] = field(default_factory=dict)
    survival_trade_offer: tuple[int, int, int] | None = None
    match_kills: list[int] = field(default_factory=list)
    match_damage: list[int] = field(default_factory=list)
    leaderboard_pending: bool = False
    leaderboard_records: list[dict[str, Any]] = field(default_factory=list)
    leaderboard_recorded: bool = False
    leaderboard_match_id: str = ""

    @property
    def vs_bot(self) -> bool:
        return (
            self.game_mode == STANDARD_MODE
            and self.settings.player_count == 1
        )

    def to_json(self) -> str:
        return json.dumps(_encode_state(self), separators=(",", ":"))

    @classmethod
    def from_json(cls, payload: str) -> MatchSession:
        session = _decode_state(json.loads(payload))
        if not isinstance(session, cls):
            raise ValueError("Stored room data is not a match session.")
        return session

    def seat_by_token(self, token: str) -> Seat | None:
        for seat in self.seats.values():
            if seat.token == token:
                return seat
        return None

    def set_settings(
        self,
        *,
        player_count: int,
        starting_hp: int,
        power_points: int,
        deck_size: int,
        host_token: str,
    ) -> None:
        if host_token != self.host_token:
            raise PermissionError("Only the host can change settings.")
        if self.phase != "lobby":
            raise RuntimeError("Settings are locked after the lobby.")
        if not (1 <= player_count <= PLAYER_COUNT_MAX):
            raise ValueError(f"Players must be 1-{PLAYER_COUNT_MAX} (1 = vs bot).")
        if not (HP_MIN <= starting_hp <= HP_MAX):
            raise ValueError(f"HP must be {HP_MIN}-{HP_MAX}.")
        if not (PP_MIN <= power_points <= PP_MAX):
            raise ValueError(f"PP must be {PP_MIN}-{PP_MAX}.")
        deck_size = clamp_deck_size(deck_size)
        if not (DECK_SIZE_MIN <= deck_size <= DECK_SIZE_MAX):
            raise ValueError(f"Deck size must be {DECK_SIZE_MIN}-{DECK_SIZE_MAX}.")
        self.settings = MatchSettings(player_count, starting_hp, power_points, deck_size)
        # Drop seats that no longer fit (bot mode only keeps seat 0).
        capacity = 1 if self.vs_bot else player_count
        for seat in list(self.seats):
            if seat >= capacity:
                del self.seats[seat]

    def join(
        self,
        name: str,
        preferred_seat: int | None = None,
        team_name: str = "",
    ) -> Seat:
        if self.phase != "lobby":
            raise RuntimeError("This room is no longer accepting players.")
        if self.vs_bot and len(self.seats) >= 1 and preferred_seat != 0:
            raise RuntimeError("This is a vs-bot room — only the host plays.")
        name = (name or "").strip()[:20] or "Player"
        capacity = 1 if self.vs_bot else self.settings.player_count
        if preferred_seat is not None and preferred_seat in self.seats:
            raise ValueError("That seat is taken.")
        if preferred_seat is not None and not (0 <= preferred_seat < capacity):
            raise ValueError("Invalid seat.")
        if preferred_seat is None:
            free = [i for i in range(capacity) if i not in self.seats]
            if not free:
                raise RuntimeError("Room is full.")
            preferred_seat = free[0]
        if preferred_seat in self.seats:
            raise ValueError("That seat is taken.")
        clean_team = " ".join(str(team_name).split())[:20]
        if self.team_mode and not clean_team:
            raise ValueError("Enter a team name.")
        seat = Seat(
            seat=preferred_seat,
            name=name,
            token=_token(),
            team_name=clean_team,
        )
        self.seats[preferred_seat] = seat
        return seat

    def start_craft(
        self,
        host_token: str,
        survival_balances: dict[int, int] | None = None,
    ) -> None:
        if host_token != self.host_token:
            raise PermissionError("Only the host can start crafting.")
        if self.phase != "lobby":
            raise RuntimeError("Craft already started.")
        need = 1 if self.vs_bot else self.settings.player_count
        if len(self.seats) < need:
            raise RuntimeError(f"Need {need} player(s) (have {len(self.seats)}).")
        if self.game_mode == SURVIVAL_DRAFT_MODE:
            if self.settings.player_count < 2:
                raise ValueError("Survival Draft requires at least two players.")
            if survival_balances is None:
                raise ValueError("Survival Draft balances are unavailable.")
            self._start_survival_draft(survival_balances)
            return
        if self.team_mode:
            team_keys = {
                " ".join(self.seats[index].team_name.split()).casefold()
                for index in range(self.settings.player_count)
            }
            if len(team_keys) < 2:
                raise ValueError("At least two different teams are needed.")
        self.phase = "craft"
        for seat in self.seats.values():
            seat.deck = []
            seat.ready = False
        self.log = (
            ["Card Lab — craft your deck. Bot builds automatically."]
            if self.vs_bot
            else ["Card Lab — craft your deck."]
        )

    def _start_survival_draft(self, balances: dict[int, int]) -> None:
        self.players = []
        self.survival_cards_to_buy = self.settings.deck_size - 1
        self.survival_kill_awarded.clear()
        self.survival_match_awarded = False
        self.survival_balance_changes.clear()
        for seat_index in range(self.settings.player_count):
            seat = self.seats[seat_index]
            balance = balances.get(seat_index)
            if balance is None or balance < self.survival_cards_to_buy:
                raise ValueError(
                    f"{seat.name} needs at least {self.survival_cards_to_buy} "
                    "Jelly Beans to finish a deck."
                )
            self.players.append(
                Player(
                    name=seat.name,
                    hp=self.settings.starting_hp,
                    max_hp=self.settings.starting_hp * 2,
                    jelly_beans=balance,
                )
            )
        self.phase = "auction"
        self.log = ["Survival Draft auction begins."]
        self._start_survival_lot()

    def _start_survival_lot(self) -> None:
        crafted_deck = make_bot_deck(
            self.settings.power_points,
            self.settings.deck_size,
        )
        self.survival_offer_card = copy.deepcopy(
            random.choice(crafted_deck[:-1])
        )
        self.survival_high_bid = 0
        self.survival_high_bidder = None
        self.survival_bid_candidates = {
            index
            for index in range(len(self.players))
            if len(self.players[index].hand) < self.survival_cards_to_buy
        }
        self.survival_last_bidder = -1
        self.survival_current_bidder = None
        self._advance_survival_auction()

    def _survival_max_bid(self, player_idx: int) -> int:
        player = self.players[player_idx]
        cards_left_after_this = max(
            0,
            self.survival_cards_to_buy - len(player.hand) - 1,
        )
        return (player.jelly_beans or 0) - cards_left_after_this

    def _advance_survival_auction(self) -> None:
        while self.phase == "auction":
            if all(
                len(player.hand) >= self.survival_cards_to_buy
                for player in self.players
            ):
                for player in self.players:
                    player.hand.append(make_mercy_card(
                        self.settings.deck_size,
                        player.hand,
                    ))
                self.phase = "play"
                self.active = random.randrange(len(self.players))
                self.log.append("All decks are complete. The battle begins.")
                self.log.append(f"Turn — {self.players[self.active].name}")
                self._turn_start_ticks()
                return

            if self.survival_offer_card is None:
                self._start_survival_lot()
                return

            minimum_bid = self.survival_high_bid + 1
            bidder = None
            for offset in range(1, len(self.players) + 1):
                index = (
                    self.survival_last_bidder + offset
                ) % len(self.players)
                if (
                    index not in self.survival_bid_candidates
                    or index == self.survival_high_bidder
                ):
                    continue
                if self._survival_max_bid(index) < minimum_bid:
                    self.survival_bid_candidates.discard(index)
                    self.log.append(
                        f"{self.players[index].name} cannot afford the minimum "
                        "bid while saving for remaining cards, so they pass."
                    )
                    continue
                bidder = index
                break

            if bidder is not None:
                self.survival_current_bidder = bidder
                return

            if self.survival_high_bidder is not None:
                winner_index = self.survival_high_bidder
                winner = self.players[winner_index]
                self._change_survival_balance(
                    winner_index,
                    -self.survival_high_bid,
                    f"spends {self.survival_high_bid} Jelly Beans",
                )
                assert self.survival_offer_card is not None
                card = copy.deepcopy(self.survival_offer_card)
                card.id = max((held.id for held in winner.hand), default=0) + 1
                winner.hand.append(card)
                self.log.append(
                    f"{winner.name} wins {card.name} for "
                    f"{self.survival_high_bid} Jelly Beans."
                )
            else:
                self.log.append("Everyone passes; the card is discarded.")
            self.survival_offer_card = None
            self.survival_high_bid = 0
            self.survival_high_bidder = None
            self.survival_bid_candidates.clear()
            self._start_survival_lot()
            return

    def submit_survival_bid(self, token: str, amount: int) -> None:
        if self.phase != "auction":
            raise RuntimeError("The Survival Draft auction is not active.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.seat != self.survival_current_bidder:
            raise RuntimeError("It is not your turn to bid.")
        minimum = self.survival_high_bid + 1
        maximum = self._survival_max_bid(seat.seat)
        if amount < minimum or amount > maximum:
            raise ValueError(f"Your bid must be between {minimum} and {maximum}.")
        self.survival_high_bid = amount
        self.survival_high_bidder = seat.seat
        self.survival_last_bidder = seat.seat
        self.log.append(f"{seat.name} bids {amount} Jelly Beans.")
        self._advance_survival_auction()

    def pass_survival_bid(self, token: str) -> None:
        if self.phase != "auction":
            raise RuntimeError("The Survival Draft auction is not active.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.seat != self.survival_current_bidder:
            raise RuntimeError("It is not your turn to bid.")
        self.survival_bid_candidates.discard(seat.seat)
        self.survival_last_bidder = seat.seat
        self.log.append(f"{seat.name} passes on the card.")
        self._advance_survival_auction()

    def offer_survival_trade(
        self,
        token: str,
        target_idx: int,
        card_id: int,
    ) -> None:
        if self.game_mode != SURVIVAL_DRAFT_MODE or self.phase != "play":
            raise RuntimeError("Trades are only available during Survival Draft.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.seat != self.active:
            raise RuntimeError("Not your turn.")
        if self.survival_trade_offer is not None:
            raise RuntimeError("A trade is already waiting for a response.")
        if not (0 <= target_idx < len(self.players)) or target_idx == seat.seat:
            raise ValueError("Choose another player to trade with.")
        if not self.players[target_idx].alive:
            raise ValueError("That player is out.")
        offered = next(
            (card for card in self.players[seat.seat].hand if card.id == card_id),
            None,
        )
        if offered is None:
            raise ValueError("That card is not in your hand.")
        self.survival_trade_offer = (seat.seat, target_idx, card_id)
        self.phase = "trade_response"
        self.log.append(
            f"{seat.name} offers {offered.name} to "
            f"{self.players[target_idx].name} for one of their cards."
        )

    def respond_survival_trade(
        self,
        token: str,
        *,
        accept: bool,
        requested_card_id: int | None = None,
    ) -> None:
        offer = self.survival_trade_offer
        if self.phase != "trade_response" or offer is None:
            raise RuntimeError("There is no trade awaiting a response.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        from_idx, to_idx, offered_id = offer
        if seat.seat != to_idx:
            raise PermissionError("Only the recipient can respond to this trade.")
        if not accept:
            self.log.append(
                f"{self.players[to_idx].name} rejects "
                f"{self.players[from_idx].name}'s trade offer."
            )
            self.survival_trade_offer = None
            self.phase = "play"
            self._finish_trade_turn()
            return
        if requested_card_id is None:
            raise ValueError("Choose a card to offer in exchange.")
        offered = next(
            (card for card in self.players[from_idx].hand if card.id == offered_id),
            None,
        )
        requested = next(
            (
                card
                for card in self.players[to_idx].hand
                if card.id == requested_card_id
            ),
            None,
        )
        if offered is None or requested is None:
            raise ValueError("One of the selected cards is no longer available.")
        self._detach_trade_card(offered, from_idx)
        self._detach_trade_card(requested, to_idx)
        self.players[from_idx].hand.remove(offered)
        self.players[to_idx].hand.remove(requested)
        offered.id = max(
            (card.id for card in self.players[to_idx].hand),
            default=0,
        ) + 1
        requested.id = max(
            (card.id for card in self.players[from_idx].hand),
            default=0,
        ) + 1
        self.players[to_idx].hand.append(offered)
        self.players[from_idx].hand.append(requested)
        self.log.append(
            f"{self.players[from_idx].name} and {self.players[to_idx].name} "
            "complete their card trade."
        )
        self.survival_trade_offer = None
        self.phase = "play"
        self._finish_trade_turn()

    def _detach_trade_card(self, card: Card, owner_idx: int) -> None:
        old_id = card.id
        owner = self.players[owner_idx]
        owner.freeze_card_cooling_ids.discard(old_id)
        owner.freeze_cooldown_turns.pop(old_id, None)
        if owner.last_card_id == old_id:
            owner.last_card_id = None
        for player in self.players:
            player.freeze_sources = [
                source
                for source in player.freeze_sources
                if not (
                    source.source_idx == owner_idx and source.card_id == old_id
                )
            ]
        self.borrows = [
            borrow
            for borrow in self.borrows
            if not (
                borrow.card.id == old_id
                and owner_idx in (borrow.owner_idx, borrow.thief_idx)
            )
        ]
        card.cooldown_remaining = 0
        card.lava_marked = False
        card.borrowed_from = None

    def _finish_trade_turn(self) -> None:
        self.borrows, return_logs = return_expired_borrows(
            self.players,
            self.active,
            self.borrows,
        )
        self.log.extend(return_logs)
        self.log.extend(tick_turn_cooldowns(self.players, self.active))
        self._advance_human_turn()

    def _change_survival_balance(
        self,
        player_idx: int,
        change: int,
        reason: str,
    ) -> None:
        player = self.players[player_idx]
        updated = (player.jelly_beans or 0) + change
        if updated < 0:
            raise ValueError("Balance cannot be negative.")
        player.jelly_beans = updated
        name_key = player.name.casefold()
        self.survival_balance_changes[name_key] = (
            self.survival_balance_changes.get(name_key, 0) + change
        )
        self.log.append(
            f"{player.name} {reason}; balance is now {updated} Jelly Beans."
        )

    def _award_survival_kills(self, before_hp: list[int], source_idx: int) -> None:
        if self.game_mode != SURVIVAL_DRAFT_MODE:
            return
        for target_idx, player in enumerate(self.players):
            if (
                target_idx < len(before_hp)
                and target_idx != source_idx
                and before_hp[target_idx] > 0
                and not player.alive
                and target_idx not in self.survival_kill_awarded
            ):
                self._change_survival_balance(
                    source_idx,
                    50,
                    "earns 50 Jelly Beans for a kill",
                )
                self.survival_kill_awarded.add(target_idx)

    def _award_survival_match_win(self, winner: str | None) -> None:
        if (
            self.game_mode != SURVIVAL_DRAFT_MODE
            or winner is None
            or self.survival_match_awarded
        ):
            return
        winner_idx = next(
            (
                index
                for index, player in enumerate(self.players)
                if player.name == winner and player.alive
            ),
            None,
        )
        if winner_idx is not None:
            self._change_survival_balance(
                winner_idx,
                100,
                "wins and earns 100 Jelly Beans",
            )
            self.survival_match_awarded = True

    def craft_next(
        self,
        token: str,
        *,
        damage: int,
        steals: bool = False,
        heavy_hit: bool = False,
        shields: bool = False,
        poisons: bool = False,
        exordia: bool = False,
        lava: bool = False,
        reaper: bool = False,
        vampire: bool = False,
        cure: bool = False,
        freeze: bool = False,
        gamble: bool = False,
        lullaby: bool = False,
        smoke: bool = False,
    ) -> Card:
        if self.phase != "craft":
            raise RuntimeError("Not in craft phase.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.ready:
            raise RuntimeError("You already finished crafting.")
        if steals and self.vs_bot:
            raise ValueError("Steal is disabled in vs-bot mode.")
        need = self.settings.deck_size - 1  # last is Mercy
        if len(seat.deck) >= need:
            raise RuntimeError("All craftable cards are done — finish with Mercy.")
        card = craft_card(
            len(seat.deck) + 1,
            damage,
            self.settings.power_points,
            seat.deck,
            steals=steals,
            heavy_hit=heavy_hit,
            shields=shields,
            poisons=poisons,
            exordia=exordia,
            lava=lava,
            reaper=reaper,
            vampire=vampire,
            cure=cure,
            freeze=freeze,
            gamble=gamble,
            lullaby=lullaby,
            smoke=smoke,
            deck_size=self.settings.deck_size,
        )
        seat.deck.append(card)
        # Vs bot: finishing the last craftable card adds Mercy and starts the match.
        if self.vs_bot and len(seat.deck) >= need:
            if len(seat.deck) == need:
                seat.deck.append(make_mercy_card(self.settings.deck_size, seat.deck))
            seat.ready = True
            self._begin_play()
        return card

    def finish_craft(self, token: str) -> None:
        if self.phase != "craft":
            raise RuntimeError("Not in craft phase.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        need = self.settings.deck_size - 1
        if len(seat.deck) < need:
            raise RuntimeError(f"Craft {need - len(seat.deck)} more card(s) first.")
        if len(seat.deck) == need:
            seat.deck.append(make_mercy_card(self.settings.deck_size, seat.deck))
        seat.ready = True
        if self.vs_bot or all(s.ready for s in self.seats.values()):
            self._begin_play()

    def randomize_deck(self, token: str) -> None:
        if self.phase != "craft":
            raise RuntimeError("Not in craft phase.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.ready:
            raise RuntimeError("You already finished crafting.")
        seat.deck = make_random_crafted_deck(
            self.settings.power_points,
            vs_bot=self.vs_bot,
            deck_size=self.settings.deck_size,
        )
        if self.vs_bot:
            seat.deck.append(make_mercy_card(self.settings.deck_size, seat.deck))
            seat.ready = True
            self.randomized_bot_deck = make_random_crafted_deck(
                self.settings.power_points,
                vs_bot=True,
                deck_size=self.settings.deck_size,
            )
            self.randomized_bot_deck.append(
                make_mercy_card(self.settings.deck_size, self.randomized_bot_deck)
            )
            self._begin_play()
        else:
            self.log.append(f"{seat.name} randomized their deck.")

    def randomize_all_decks(self, token: str) -> None:
        host_seat = self.seat_by_token(token)
        if token != self.host_token or host_seat is None:
            raise PermissionError("Only the host can randomize all decks.")
        if self.phase != "craft":
            raise RuntimeError("Not in craft phase.")
        if any(
            seat.deck
            for index, seat in self.seats.items()
            if index != host_seat.seat
        ):
            raise RuntimeError(
                "Random All is unavailable after another player has started crafting."
            )
        for seat in self.seats.values():
            seat.deck = make_random_crafted_deck(
                self.settings.power_points,
                vs_bot=self.vs_bot,
                deck_size=self.settings.deck_size,
            )
            seat.deck.append(make_mercy_card(self.settings.deck_size, seat.deck))
            seat.ready = True
        if self.vs_bot:
            self.randomized_bot_deck = make_random_crafted_deck(
                self.settings.power_points,
                vs_bot=True,
                deck_size=self.settings.deck_size,
            )
            self.randomized_bot_deck.append(
                make_mercy_card(self.settings.deck_size, self.randomized_bot_deck)
            )
        self._begin_play()

    def import_deck(self, token: str, data: dict[str, Any]) -> str:
        if self.phase != "craft":
            raise RuntimeError("Decks can only be imported during Card Lab.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.ready:
            raise RuntimeError("You already finished crafting.")
        cards, power_points, deck_name = validate_deck_export(data)
        craftables = [card for card in cards if not card.heal_any]
        craft_slots = self.settings.deck_size - 1
        craftables = craftables[:craft_slots]
        for index, card in enumerate(craftables, start=1):
            card.id = index
            card.borrowed_from = None
            card.cooldown_remaining = 0
            card.lava_marked = False
            card.exordia_uses = 0
            card.exordia_charged = False
        seat.deck = craftables
        self.settings.power_points = power_points
        message = (
            f"Imported '{deck_name}' ({len(craftables)} craftable cards, "
            f"{power_points} PP)."
        )
        self.log.append(f"{seat.name} imported '{deck_name}'.")
        return message

    def export_deck(self, token: str) -> dict[str, Any]:
        if self.phase != "craft":
            raise RuntimeError("Decks can only be exported during Card Lab.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if len(seat.deck) != self.settings.deck_size:
            raise RuntimeError("Finish your deck before exporting it.")
        return build_deck_export(
            seat.deck,
            power_points=self.settings.power_points,
            deck_size=self.settings.deck_size,
            name=f"{seat.name}'s Deck",
        )

    def _begin_play(self) -> None:
        self.log = []
        if self.vs_bot:
            human = self.seats[0]
            bot_deck = self.randomized_bot_deck or make_bot_deck(
                self.settings.power_points, self.settings.deck_size
            )
            self.randomized_bot_deck = None
            self.players = make_solo_players(
                human.deck, bot_deck, self.settings.starting_hp
            )
            self.players[0].name = human.name
            # ensure bot name stays BOT_NAME
            self.players[1].name = BOT_NAME
        else:
            ordered = [self.seats[i] for i in range(self.settings.player_count)]
            decks = [copy.deepcopy(s.deck) for s in ordered]
            self.players = make_players_from_mixed_decks(
                decks, self.settings.starting_hp
            )
            for i, seat in enumerate(ordered):
                self.players[i].name = seat.name
        self.team_assignments = []
        self.team_display_names = {}
        self.team_last_active = {}
        if self.team_mode:
            for seat in (self.seats[i] for i in range(self.settings.player_count)):
                team_key = " ".join(seat.team_name.split()).casefold()
                self.team_assignments.append(team_key)
                self.team_display_names.setdefault(team_key, seat.team_name)
            for team_key in set(self.team_assignments):
                if self.team_assignments.count(team_key) == 1:
                    index = self.team_assignments.index(team_key)
                    self.players[index].max_hp *= 2
                    self.players[index].hp = min(
                        self.players[index].hp * 2,
                        self.players[index].max_hp,
                    )
        self.zombie_human_count = len(self.players)
        self.zombie_indices.clear()
        self.zombies_spawned = 0
        self.zombie_floor = 1 if self.game_mode == ZOMBIE_TOWER_MODE else 0
        self.zombie_floor_waiting = False
        self.zombie_round_acted.clear()
        self.active = random.randrange(self.zombie_human_count)
        if self.team_mode:
            self.team_last_active[self.team_assignments[self.active]] = self.active
        self.borrows = []
        self.pending_card_id = None
        self.phase = "play"
        self.match_started_at = time.time()
        self.match_kills = [0 for _ in self.players]
        self.match_damage = [0 for _ in self.players]
        self.leaderboard_pending = self.game_mode == STANDARD_MODE
        self.leaderboard_records = []
        self.leaderboard_recorded = False
        self.leaderboard_match_id = _token()
        self.winner_name = None
        if self.game_mode == ZOMBIE_TOWER_MODE:
            self._assign_zombie_roles()
            self._spawn_zombies_for_floor()
        self.log.append(f"Match start — {self.players[self.active].name}'s turn.")
        self._turn_start_ticks()

    def _assign_zombie_roles(self) -> None:
        roles: list[str] = []
        while len(roles) < self.zombie_human_count:
            roles.extend(random.sample(JUPITER_CHARACTERS, len(JUPITER_CHARACTERS)))
        for player, character in zip(self.players[: self.zombie_human_count], roles):
            player.character = character
            self.log.append(f"{player.name} is {character}.")
            if character == SPEED_CHARACTER:
                player.hp *= 2
                player.max_hp *= 2
                self.log.append(f"{player.name} gets 2x HP.")
            elif character == CASEOH_CHARACTER:
                self.log.append(f"{player.name} gets 2x damage.")
            elif character == OALGO_CHARACTER:
                self.log.append(f"{player.name} takes half damage.")
            elif character == KREEKCRAFT_CHARACTER:
                existing_specials = {
                    field
                    for field in UNIQUE_CARD_FIELDS
                    if any(getattr(card, field) for card in player.hand)
                }
                special_flags = [
                    "heavy_hit",
                    "shields",
                    "poisons",
                    "lava",
                    "reaper",
                    "vampire",
                    "cure",
                    "freeze",
                    "gamble",
                    "lullaby",
                    "smoke",
                ]
                if self.settings.power_points > STEAL_PP_COST:
                    special_flags.append("steals")
                special_flags = [
                    flag
                    for flag in special_flags
                    if flag not in existing_specials
                ]
                chosen = random.sample(special_flags, 2)
                bonus: list[Card] = []
                for slot, flag in enumerate(chosen, start=1):
                    damage = 0
                    if flag == "steals":
                        damage = random.randint(
                            0,
                            stat_budget(self.settings.power_points, True),
                        )
                    elif flag == "heavy_hit":
                        damage = random.randint(0, self.settings.power_points)
                    elif flag == "poisons":
                        damage = self.settings.power_points
                    elif flag == "vampire":
                        damage = random.randint(1, self.settings.power_points)
                    bonus.append(
                        craft_card(
                            slot,
                            damage,
                            self.settings.power_points,
                            bonus,
                            **{flag: True},
                            deck_size=3,
                        )
                    )
                next_id = max((card.id for card in player.hand), default=0) + 1
                for offset, card in enumerate(bonus):
                    card.id = next_id + offset
                    player.hand.append(card)
                self.log.append(f"{player.name} gets 2 extra unique cards.")

    def _spawn_zombies_for_floor(self) -> None:
        self.zombie_indices.clear()
        for _ in range(self.zombie_floor):
            health = ZOMBIE_BASE_HEALTH + (
                self.zombie_floor - 1
            ) * ZOMBIE_HEALTH_PER_FLOOR
            self.zombies_spawned += 1
            zombie = Player(
                name=f"Zombie {self.zombies_spawned}",
                hp=health,
                max_hp=health,
                is_keis=True,
            )
            self.zombie_indices.add(len(self.players))
            self.players.append(zombie)
            self.log.append(
                f"{zombie.name} joins floor {self.zombie_floor} with {health} HP."
            )

    def _zombie_floor_is_cleared(self) -> bool:
        return bool(self.zombie_indices) and not any(
            self.players[index].alive for index in self.zombie_indices
        )

    def start_next_floor(self, token: str) -> None:
        if token != self.host_token:
            raise PermissionError("Only the host can start the next floor.")
        if self.phase != "floor_clear" or not self.zombie_floor_waiting:
            raise RuntimeError("The current floor has not been cleared.")
        self.zombie_floor_waiting = False
        self.zombie_floor += 1
        self.zombie_round_acted.clear()
        for player in self.players[: self.zombie_human_count]:
            if not player.alive:
                continue
            player.max_hp += 50
            self.log.append(f"{player.name}'s max HP increases by 50.")
            self.log.extend(apply_heal(player, 100))
        for index in sorted(self.zombie_indices, reverse=True):
            del self.players[index]
        self._spawn_zombies_for_floor()
        self.phase = "play"
        self._advance_human_turn()

    def _turn_start_ticks(self) -> None:
        while self.players and self.phase == "play":
            for line in tick_reaper_marks(
                self.players,
                on_damage=self._record_match_damage,
            ):
                self.log.append(line)
            winner = self._winner_name()
            if winner is not None:
                self._award_survival_match_win(winner)
                self.phase = "game_over"
                self.winner_name = winner
                self.log.append(f"{winner} wins!")
                return

            player = self.players[self.active]
            if not player.alive:
                nxt = self._next_turn_index()
                if nxt is None:
                    self.phase = "game_over"
                    self.log.append("No living players left.")
                    return
                self.active = nxt
                continue

            for line in tick_poisons_on_turn_start(
                player,
                self.players,
                on_damage=lambda source_idx, amount: self._record_match_damage(
                    source_idx, self.active, amount
                ),
            ):
                self.log.append(line)
            winner = self._winner_name()
            if winner is not None:
                self._award_survival_match_win(winner)
                self.phase = "game_over"
                self.winner_name = winner
                self.log.append(f"{winner} wins!")
                return
            if not player.alive:
                nxt = self._next_turn_index()
                if nxt is None:
                    self.phase = "game_over"
                    self.log.append("No living players left.")
                    return
                self.active = nxt
                continue
            if player.stun_turns > 0:
                player.stun_turns -= 1
                self.log.append(f"{player.name} is stunned and loses their turn.")
                if player.stun_turns > 0:
                    self.log.append(
                        f"({player.stun_turns} stun turn(s) remain.)"
                    )
                self.borrows, return_logs = return_expired_borrows(
                    self.players, self.active, self.borrows
                )
                self.log.extend(return_logs)
                self.log.extend(tick_turn_cooldowns(self.players, self.active))
                winner = self._winner_name()
                if winner is not None:
                    self._award_survival_match_win(winner)
                    self.phase = "game_over"
                    self.winner_name = winner
                    self.log.append(f"{winner} wins!")
                    return
                if self.game_mode == ZOMBIE_TOWER_MODE:
                    self.zombie_round_acted.add(self.active)
                    if self._advance_zombie_round():
                        return
                nxt = self._next_turn_index()
                if nxt is None:
                    self.phase = "game_over"
                    self.log.append("No living players left.")
                    return
                self.active = nxt
                self.log.append(f"Turn — {self.players[self.active].name}")
                continue
            return

    def _winner_name(self) -> str | None:
        if self.game_mode == ZOMBIE_TOWER_MODE:
            if not any(
                player.alive for player in self.players[: self.zombie_human_count]
            ):
                return "Zombies"
            return None
        if self.team_mode:
            living_teams = {
                self.team_assignments[index]
                for index, player in enumerate(self.players)
                if player.alive and index < len(self.team_assignments)
            }
            if len(living_teams) == 1:
                team = next(iter(living_teams))
                return self.team_display_names.get(team, team)
            return None
        winner = check_winner(self.players)
        return winner.name if winner is not None else None

    def _next_turn_index(self) -> int | None:
        if self.game_mode == ZOMBIE_TOWER_MODE:
            return next_alive_index(
                self.players[: self.zombie_human_count],
                self.active,
            )
        if self.team_mode and len(self.team_assignments) == len(self.players):
            teams = list(dict.fromkeys(self.team_assignments))
            team_sizes = [self.team_assignments.count(team) for team in teams]
            if len(teams) == 2 and team_sizes[0] != team_sizes[1]:
                current_team = self.team_assignments[self.active]
                next_team = teams[(teams.index(current_team) + 1) % len(teams)]
                roster = [
                    index
                    for index, team in enumerate(self.team_assignments)
                    if team == next_team
                ]
                last_active = self.team_last_active.get(next_team)
                start = roster.index(last_active) + 1 if last_active in roster else 0
                for offset in range(len(roster)):
                    index = roster[(start + offset) % len(roster)]
                    if self.players[index].alive:
                        self.team_last_active[next_team] = index
                        return index
        return next_alive_index(self.players, self.active)

    def _advance_human_turn(self) -> None:
        if self.game_mode == ZOMBIE_TOWER_MODE and self._advance_zombie_round():
            return
        nxt = self._next_turn_index()
        if nxt is None:
            self.phase = "game_over"
            self.winner_name = "Zombies" if self.game_mode == ZOMBIE_TOWER_MODE else None
            return
        self.active = nxt
        self.log.append(f"Turn — {self.players[self.active].name}")
        self._turn_start_ticks()

    def _advance_zombie_round(self) -> bool:
        if self.game_mode != ZOMBIE_TOWER_MODE:
            return False
        winner = self._winner_name()
        if winner is not None:
            self.phase = "game_over"
            self.winner_name = winner
            self.log.append(f"{winner} wins!")
            return True
        if self._zombie_floor_is_cleared():
            self.phase = "floor_clear"
            self.zombie_floor_waiting = True
            self.log.append(f"Floor {self.zombie_floor} cleared!")
            return True
        living_humans = {
            index
            for index, player in enumerate(self.players[: self.zombie_human_count])
            if player.alive
        }
        if living_humans and living_humans.issubset(self.zombie_round_acted):
            self._run_zombie_round()
            winner = self._winner_name()
            if winner is not None:
                self.phase = "game_over"
                self.winner_name = winner
                self.log.append(f"{winner} wins!")
                return True
            if self._zombie_floor_is_cleared():
                self.phase = "floor_clear"
                self.zombie_floor_waiting = True
                self.log.append(f"Floor {self.zombie_floor} cleared!")
                return True
            self.zombie_round_acted.clear()
        return False

    def _run_zombie_round(self) -> None:
        damage = ZOMBIE_BASE_ATTACK_DAMAGE + (
            self.zombie_floor - 1
        ) * ZOMBIE_DAMAGE_PER_FLOOR
        for zombie_idx in sorted(self.zombie_indices):
            zombie = self.players[zombie_idx]
            if not zombie.alive:
                continue
            for line in tick_poisons_on_turn_start(zombie, self.players):
                self.log.append(line)
            if not zombie.alive:
                continue
            if zombie.stun_turns > 0:
                zombie.stun_turns -= 1
                self.log.append(f"{zombie.name} is stunned and misses its attack.")
            else:
                living_humans = [
                    index
                    for index, player in enumerate(
                        self.players[: self.zombie_human_count]
                    )
                    if player.alive
                ]
                if not living_humans:
                    return
                target_idx = random.choice(living_humans)
                target = self.players[target_idx]
                self.log.append(
                    f"{zombie.name} attacks {target.name} for {damage} damage."
                )
                self.log.extend(
                    apply_damage(
                        target,
                        damage,
                        players=self.players,
                        source_frozen=zombie.freeze_skip_turns > 0,
                    )
                )
            self.log.extend(tick_freeze_on_turn_end(self.players, zombie_idx))
            self.log.extend(tick_turn_cooldowns(self.players, zombie_idx))

    def play_card(self, token: str, card_id: int) -> None:
        if self.phase != "play":
            raise RuntimeError("Not in play phase.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.seat != self.active:
            raise RuntimeError("Not your turn.")
        player = self.players[self.active]
        card = next((c for c in player.hand if c.id == card_id), None)
        if card is None:
            raise ValueError("Card not in your hand.")
        if card.freeze and any(held.lava_marked for held in player.hand):
            raise RuntimeError("You cannot use Freeze while you have a lava-marked card.")
        if card_is_cooling(player, card):
            raise RuntimeError("That card is cooling down.")
        self.pending_card_id = card_id

    def _valid_target_indices(self, card: Card) -> list[int]:
        if self.game_mode == ZOMBIE_TOWER_MODE:
            humans = [
                i
                for i, player in enumerate(self.players[: self.zombie_human_count])
                if player.alive
            ]
            if card.heal_any or card.cure:
                return humans
            has_zombie_effect = (
                card.damage > 0
                or card.poisons
                or card.lava
                or card.reaper
                or card.vampire
                or card.freeze
                or card.gamble
                or card.lullaby
                or card.smoke
                or card.roulette
            )
            if has_zombie_effect:
                return [
                    i
                    for i in sorted(self.zombie_indices)
                    if self.players[i].alive
                ]
            return [self.active] if self.players[self.active].alive else []
        if self.team_mode:
            team = self.team_assignments[self.active]
            teammates = [
                i
                for i, player in enumerate(self.players)
                if player.alive and self.team_assignments[i] == team
            ]
            if card.cure:
                return teammates
            if card.heal_any:
                return [i for i, player in enumerate(self.players) if player.alive]
            _, heal = effective_card_stats(card)
            has_target_effect = (
                card.damage > 0
                or card.steals
                or card.heavy_hit
                or card.poisons
                or card.lava
                or card.reaper
                or card.vampire
                or card.freeze
                or card.gamble
                or card.lullaby
                or card.smoke
            )
            if not has_target_effect:
                return teammates if heal > 0 else [self.active]
            opponents = [
                i
                for i, player in enumerate(self.players)
                if i != self.active
                and player.alive
                and self.team_assignments[i] != team
            ]
            if heal > 0:
                return opponents + [i for i in teammates if i != self.active]
            return opponents or [self.active]
        if card.heal_any:
            return [i for i, player in enumerate(self.players) if player.alive]
        if card.exordia and not card.exordia_charged:
            return [self.active]
        if not (
            card.damage > 0
            or card.steals
            or card.heavy_hit
            or card.poisons
            or card.exordia
            or card.lava
            or card.reaper
            or card.vampire
            or card.freeze
            or card.gamble
            or card.lullaby
            or card.smoke
        ):
            return [self.active]
        opponents = [
            i
            for i, player in enumerate(self.players)
            if i != self.active and player.alive
        ]
        return opponents or [self.active]

    def choose_target(self, token: str, target_idx: int) -> None:
        if self.phase != "play":
            raise RuntimeError("Not in play phase.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.seat != self.active:
            raise RuntimeError("Not your turn.")
        if self.pending_card_id is None:
            raise RuntimeError("Pick a card first.")
        if not (0 <= target_idx < len(self.players)):
            raise ValueError("Invalid target.")
        target = self.players[target_idx]
        if not target.alive:
            raise ValueError("That player is out.")
        player = self.players[self.active]
        card = next((c for c in player.hand if c.id == self.pending_card_id), None)
        if card is None:
            self.pending_card_id = None
            raise ValueError("Card no longer in hand.")
        if target_idx not in self._valid_target_indices(card):
            raise ValueError("That card cannot target this player.")
        self.pending_card_id = None
        self._execute_play(card, target_idx)

    def _execute_play(self, card: Card, target_idx: int) -> None:
        player = self.players[self.active]
        target = self.players[target_idx]
        before_hp = [current.hp for current in self.players]
        self.log.append(f"{player.name} plays {card.name} → {target.name}")
        is_teammate_target = (
            self.team_mode
            and target_idx != self.active
            and self.team_assignments[target_idx]
            == self.team_assignments[self.active]
        )
        if card.cure and target_idx != self.active:
            lines = resolve_play(
                card,
                self.players,
                self.active,
                target_idx,
                self.borrows,
                cure_target_idx=target_idx,
            )
        elif is_teammate_target:
            lines = resolve_team_heal(card, target)
        else:
            lines = resolve_play(
                card, self.players, self.active, target_idx, self.borrows
            )
        self.log.extend(lines)
        self._record_match_action_damage(before_hp, self.active)
        mark_card_played(player, card)
        self._award_survival_kills(before_hp, self.active)

        winner = self._winner_name()
        if winner is not None:
            self._award_survival_match_win(winner)
            self.phase = "game_over"
            self.winner_name = winner
            self.pending_card_id = None
            self.log.append(f"{winner} wins!")
            return

        return_logs = return_expired_borrows(self.players, self.active, self.borrows)
        self.log.extend(return_logs)
        cd_logs = tick_turn_cooldowns(self.players, self.active)
        self.log.extend(cd_logs)

        self.pending_card_id = None
        if self.game_mode == ZOMBIE_TOWER_MODE:
            self.zombie_round_acted.add(self.active)
        self._advance_human_turn()

    def _record_match_damage(
        self, source_idx: int, target_idx: int, amount: int
    ) -> None:
        if (
            not self.leaderboard_pending
            or self.game_mode != STANDARD_MODE
            or amount <= 0
            or source_idx == target_idx
            or source_idx < 0
            or target_idx < 0
            or source_idx >= len(self.players)
            or target_idx >= len(self.players)
        ):
            return
        if (
            self.team_mode
            and len(self.team_assignments) == len(self.players)
            and self.team_assignments[source_idx] == self.team_assignments[target_idx]
        ):
            return
        self.match_damage[source_idx] += amount
        if not self.players[target_idx].alive:
            self.match_kills[source_idx] += 1

    def _record_match_action_damage(
        self, before_hp: list[int], source_idx: int
    ) -> None:
        if not self.leaderboard_pending:
            return
        for target_idx, player in enumerate(self.players):
            if target_idx < len(before_hp):
                damage = before_hp[target_idx] - player.hp
                if damage > 0:
                    self._record_match_damage(source_idx, target_idx, damage)

    def prepare_leaderboard_records(self) -> None:
        if (
            self.phase != "game_over"
            or not self.leaderboard_pending
            or self.game_mode != STANDARD_MODE
        ):
            return
        winning_indices: set[int] = set()
        if self.team_mode and len(self.team_assignments) == len(self.players):
            living_teams = {
                self.team_assignments[index]
                for index, player in enumerate(self.players)
                if player.alive
            }
            if len(living_teams) == 1:
                winning_team = next(iter(living_teams))
                winning_indices = {
                    index
                    for index, team in enumerate(self.team_assignments)
                    if team == winning_team
                }
        elif self.winner_name is not None:
            winning_indices = {
                index
                for index, player in enumerate(self.players)
                if player.alive and player.name == self.winner_name
            }
        self.leaderboard_records = [
            {
                "name": player.name,
                "won": index in winning_indices,
                "kills": self.match_kills[index],
                "damage": self.match_damage[index],
            }
            for index, player in enumerate(self.players)
        ]
        self.leaderboard_pending = False

    def bot_should_act(self) -> bool:
        return (
            self.phase == "play"
            and bool(self.players)
            and self.players[self.active].is_bot
        )

    def run_one_bot_turn(self) -> None:
        """Resolve one bot turn (no-op if it is not the bot's turn)."""
        if not self.bot_should_act():
            return
        choice = bot_choose_play(
            self.players, self.active, self.settings.starting_hp
        )
        if choice is None:
            self.log.append(f"{BOT_NAME} has no playable cards — skipping turn.")
            nxt = next_alive_index(self.players, self.active)
            if nxt is None:
                self.phase = "game_over"
                return
            self.active = nxt
            self.log.append(f"Turn — {self.players[self.active].name}")
            self._turn_start_ticks()
            return
        card, target_idx, reason = choice
        self.log.append(f"{BOT_NAME} thinks: {reason}")
        self._execute_play(card, target_idx)

    def cancel_pending(self, token: str) -> None:
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.seat != self.active:
            raise RuntimeError("Not your turn.")
        self.pending_card_id = None

    def surrender(self, token: str) -> None:
        if self.phase not in ("play", "floor_clear"):
            raise RuntimeError("You cannot surrender right now.")
        seat = self.seat_by_token(token)
        if seat is None:
            raise PermissionError("Unknown player.")
        if seat.seat != self.active or seat.seat >= len(self.players):
            raise RuntimeError("Only the active player can surrender.")
        player = self.players[seat.seat]
        if not player.alive:
            raise RuntimeError("You are already eliminated.")
        player.hp = 0
        self.pending_card_id = None
        self.log.append(f"{player.name} surrenders.")
        if self.game_mode == ZOMBIE_TOWER_MODE:
            self.zombie_round_acted.add(seat.seat)
        winner = self._winner_name()
        if winner is not None:
            self._award_survival_match_win(winner)
            self.phase = "game_over"
            self.winner_name = winner
            self.log.append(f"{winner} wins!")
            return
        if self.phase == "play":
            self._advance_human_turn()

    def view_for(self, token: str | None) -> dict[str, Any]:
        seat = self.seat_by_token(token) if token else None
        settings = self.settings
        seat_rows: list[dict[str, Any]] = []
        if self.vs_bot:
            human = self.seats.get(0)
            seat_rows.append(
                {
                    "seat": 0,
                    "name": human.name if human else None,
                    "ready": human.ready if human else False,
                    "crafted": len(human.deck) if human else 0,
                    "filled": human is not None,
                }
            )
            seat_rows.append(
                {
                    "seat": 1,
                    "name": BOT_NAME,
                    "ready": True,
                    "crafted": settings.deck_size if self.phase != "lobby" else 0,
                    "filled": True,
                    "is_bot": True,
                }
            )
        else:
            for i in range(settings.player_count):
                seat_rows.append(
                    {
                        "seat": i,
                        "name": self.seats[i].name if i in self.seats else None,
                        "team_name": (
                            self.seats[i].team_name if i in self.seats else None
                        ),
                        "ready": self.seats[i].ready if i in self.seats else False,
                        "crafted": len(self.seats[i].deck) if i in self.seats else 0,
                        "filled": i in self.seats,
                    }
                )
        payload: dict[str, Any] = {
            "code": self.code,
            "phase": self.phase,
            "is_host": bool(token and token == self.host_token),
            "your_seat": seat.seat if seat else None,
            "vs_bot": self.vs_bot,
            "game_mode": self.game_mode,
            "team_mode": self.team_mode,
            "team_assignments": list(self.team_assignments),
            "zombie_floor": self.zombie_floor,
            "zombie_floor_waiting": self.zombie_floor_waiting,
            "settings": {
                "player_count": settings.player_count,
                "starting_hp": settings.starting_hp,
                "power_points": settings.power_points,
                "deck_size": settings.deck_size,
                "allow_duplicates": allows_duplicate_archetypes(settings.deck_size),
                "mercy_heal": FIFTH_CARD_HEAL,
                "vs_bot": self.vs_bot,
                "game_mode": self.game_mode,
                "team_mode": self.team_mode,
            },
            "seats": seat_rows,
            "log": self.log[-40:],
            "winner": self.winner_name,
            "match_results": (
                list(self.leaderboard_records)
                if self.phase == "game_over"
                else []
            ),
            "active": self.active
            if self.phase in (
                "play",
                "game_over",
                "floor_clear",
                "trade_response",
            )
            else None,
            "pending_card_id": self.pending_card_id
            if seat and seat.seat == self.active
            else None,
            "players": [],
            "your_hand": [],
            "your_deck": [],
            "craft": None,
            "can_random_all": bool(
                self.phase == "craft"
                and token == self.host_token
                and seat is not None
                and not any(
                    player_seat.deck
                    for index, player_seat in self.seats.items()
                    if index != seat.seat
                )
            ),
            "can_import_deck": bool(
                self.phase == "craft" and seat is not None and not seat.ready
            ),
            "can_export_deck": bool(
                self.phase == "craft"
                and seat is not None
                and len(seat.deck) == settings.deck_size
            ),
            "match_elapsed_seconds": (
                max(0, int(time.time() - self.match_started_at))
                if self.match_started_at is not None
                else 0
            ),
            "auction": None,
            "trade_offer": None,
            "is_trade_recipient": False,
        }

        if self.phase in (
            "play",
            "game_over",
            "floor_clear",
            "auction",
            "trade_response",
        ):
            for i, p in enumerate(self.players):
                payload["players"].append(
                    {
                        "seat": i,
                        "name": p.name,
                        "hp": p.hp,
                        "max_hp": p.max_hp,
                        "alive": p.alive,
                        "shield": p.shield_charges > 0,
                        "poisoned": p.poisoned,
                        "reaper_marked": bool(p.reaper_marks),
                        "vampire_marked": bool(p.vampire_marks),
                        "frozen_turns": p.freeze_skip_turns,
                        "stunned_turns": p.stun_turns,
                        "smoked_turns": p.smoke_turns,
                        "character": p.character,
                        "jelly_beans": p.jelly_beans,
                        "team_name": (
                            self.team_display_names.get(
                                self.team_assignments[i],
                                self.team_assignments[i],
                            )
                            if i < len(self.team_assignments)
                            else None
                        ),
                        "is_zombie": i in self.zombie_indices,
                        "hand_count": len(p.hand),
                        "is_active": i == self.active,
                        "is_bot": p.is_bot,
                    }
                )
            if seat is not None and seat.seat < len(self.players):
                me = self.players[seat.seat]
                payload["your_hand"] = [
                    _public_card(c, cooling=card_is_cooling(me, c)) for c in me.hand
                ]
                if (
                    self.pending_card_id is not None
                    and seat.seat == self.active
                ):
                    pending = next(
                        (c for c in me.hand if c.id == self.pending_card_id), None
                    )
                    payload["pending_targets"] = (
                        self._valid_target_indices(pending) if pending is not None else []
                    )

        if self.survival_trade_offer is not None:
            from_idx, to_idx, offered_id = self.survival_trade_offer
            offered = next(
                (
                    card
                    for card in self.players[from_idx].hand
                    if card.id == offered_id
                ),
                None,
            )
            payload["trade_offer"] = {
                "from": from_idx,
                "from_name": self.players[from_idx].name,
                "to": to_idx,
                "to_name": self.players[to_idx].name,
                "card": _public_card(offered) if offered is not None else None,
            }
            payload["is_trade_recipient"] = bool(
                seat is not None and seat.seat == to_idx
            )

        if self.phase == "auction":
            bidder = self.survival_current_bidder
            payload["auction"] = {
                "card": (
                    _public_card(self.survival_offer_card)
                    if self.survival_offer_card is not None
                    else None
                ),
                "current_bidder": bidder,
                "is_your_turn": bool(seat and seat.seat == bidder),
                "high_bid": self.survival_high_bid,
                "high_bidder": self.survival_high_bidder,
                "minimum_bid": self.survival_high_bid + 1,
                "maximum_bid": (
                    self._survival_max_bid(seat.seat)
                    if seat is not None and seat.seat == bidder
                    else None
                ),
                "remaining_cards": (
                    max(0, self.survival_cards_to_buy - len(self.players[seat.seat].hand))
                    if seat is not None and seat.seat < len(self.players)
                    else 0
                ),
            }

        if self.phase == "craft" and seat is not None:
            need = settings.deck_size - 1
            crafted = len(seat.deck)
            pp = settings.power_points
            can_add_unique = (
                settings.deck_size != DECK_SIZE
                or unique_card_total(seat.deck) < MAX_UNIQUE_CARDS_IN_DECK
            )
            payload["your_deck"] = [_public_card(c) for c in seat.deck]
            payload["craft"] = {
                "slot": min(crafted + 1, settings.deck_size),
                "need_craftable": need,
                "crafted": crafted,
                "ready": seat.ready,
                "done_craftable": crafted >= need,
                "budget_full": pp,
                "can_steal": (
                    can_add_unique
                    and (not self.vs_bot)
                    and can_add_steal_card(seat.deck, pp)
                ),
                "can_heavy": can_add_unique and can_add_heavy_hit_card(seat.deck),
                "can_shield": (
                    can_add_unique and can_add_shield_card(seat.deck, pp)
                ),
                "can_poison": can_add_unique and can_add_poison_card(seat.deck),
                "can_exordia": can_add_unique
                and not any(c.exordia for c in seat.deck),
                "can_lava": can_add_unique and not any(c.lava for c in seat.deck),
                "can_reaper": can_add_unique and not any(c.reaper for c in seat.deck),
                "can_vampire": can_add_unique and can_add_vampire_card(seat.deck),
                "can_cure": can_add_unique and not any(c.cure for c in seat.deck),
                "can_gamble": can_add_unique and not any(c.gamble for c in seat.deck),
                "can_lullaby": can_add_unique
                and not any(c.lullaby for c in seat.deck),
                "can_smoke": can_add_unique and not any(c.smoke for c in seat.deck),
                "can_freeze": can_add_unique and not any(c.freeze for c in seat.deck),
                "budget_steal": stat_budget(pp, True),
                "budget_shield": stat_budget(pp, shields=True),
            }
            payload["craft"]["can_randomize"] = not seat.ready
        return payload


_STATE_TYPES = {
    item.__name__: item
    for item in (
        ActiveBorrow,
        ActivePoison,
        ActiveReaper,
        ActiveVampireMark,
        Card,
        FreezeSource,
        MatchSettings,
        Player,
        Seat,
        MatchSession,
    )
}


def _encode_state(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {
            "$type": type(value).__name__,
            "fields": {
                item.name: _encode_state(getattr(value, item.name))
                for item in fields(value)
            },
        }
    if isinstance(value, dict):
        return {
            "$dict": [
                [_encode_state(key), _encode_state(item)]
                for key, item in value.items()
            ]
        }
    if isinstance(value, set):
        return {"$set": [_encode_state(item) for item in value]}
    if isinstance(value, (list, tuple)):
        return [_encode_state(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise TypeError(f"Unsupported match-state value: {type(value).__name__}")


def _decode_state(value: Any) -> Any:
    if isinstance(value, list):
        return [_decode_state(item) for item in value]
    if not isinstance(value, dict):
        return value
    if "$set" in value:
        return {_decode_state(item) for item in value["$set"]}
    if "$dict" in value:
        return {
            _decode_state(key): _decode_state(item)
            for key, item in value["$dict"]
        }
    if "$type" in value:
        state_type = _STATE_TYPES.get(value["$type"])
        if state_type is None:
            raise ValueError("Stored room data contains an unknown game type.")
        values = {
            name: _decode_state(item)
            for name, item in value["fields"].items()
        }
        return state_type(**values)
    raise ValueError("Stored room data has an invalid shape.")
