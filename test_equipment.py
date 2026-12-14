"""v232 equipment effects, including the exact replies sent by TableSelfSeatUI."""
import struct
import unittest

from chibi import game_protocol as wire
from chibi.actions import legal_actions
from chibi.cards import SLOTS
from chibi.engine import Game
from chibi.match import DISCARD, EQUIP, HAND, NONE, POSITION, Match
from chibi.model import Action
from chibi.wire_ids import SPELL
from test_game_protocol import TableClient


def decline(game, p, prompt, opts, optional, context):
    return None if optional else opts[0]


class EquipmentTest(unittest.TestCase):
    def setUp(self, mode="05p"):
        self.game = g = Game(mode, 3)
        for i in range(g.capacity):
            g.ready(g.join(str(i), decline))
        g.assign_roles()
        self.p, self.q, self.t = g.players[:3]
        self.p.phase, g.current = "play", self.p
        for player in g.players:
            g.set_general(player, "caocao", full=True)
            player.skills.clear()
            player.hp = player.max_hp = 8
        self.client = TableClient()
        self.match = Match(g, {0: self.client}, 1)
        self.match.revealed = True
        self.match.bot_delay = lambda *args: None
        g.observer = self.match.event
        self.match.sync()
        self.packets = self.client.packets
        self.packets.clear()

    def give(self, p, name, suit=None):
        c = next(c for c in self.game.pile if c.name == name and (not suit or c.suit == suit))
        self.game.pile.remove(c)
        p.hand.append(c)
        return c

    def play(self, p, name, *targets, suit=None):
        c = self.give(p, name, suit)
        self.match.sync()
        self.game.play_action(p, Action(name, (c,), targets))
        return c

    def effect(self, p, equip, targets=(), cards=(), params=(0, 0)):
        return 21212, wire.spell_packet(self.match.seats[p], SPELL[equip.name], wire.card_id(equip),
                                        tuple(map(wire.card_id, cards)), targets, params, owner=255)

    def script(self, *steps):
        self.p.controller = self.match.choose
        replies = iter(steps)

        def answer(mid, data):
            if mid in (21214, 21215, 21217) and data[4] == 0:
                expected, packet = next(replies, (None, None))
                prompt = (mid, struct.unpack_from("<H", data, 9)[0]) if mid != 21214 else (mid, data[5])
                self.assertEqual(prompt, expected)
                self.match.submit(0, *packet)
        self.client.on_send = answer
        self.addCleanup(lambda: self.assertIsNone(next(replies, None)))

    def test_all_mounts_move_and_change_distance_without_triggering_spells(self):
        for name, slot in SLOTS.items():
            if slot in ("offense", "defense"):
                owner = self.p if slot == "offense" else self.t
                mount = self.play(owner, name)
                self.assertEqual(self.match.positions[mount], (EQUIP, self.match.seats[owner]))
                self.assertEqual(self.game.distance(self.p, self.t), 1 if slot == "offense" else 3)
                self.game.move(owner, mount, self.game.discard)
                self.assertEqual(self.game.distance(self.p, self.t), 2)
        self.assertFalse(any(mid == 21212 for mid, _ in self.packets))

    def test_shield_dark_elemental_and_two_card_slashes(self):
        shield = self.play(self.q, "renwang_shield")
        self.play(self.p, "thunder_slash", self.q)
        self.play(self.p, "slash", self.q, suit="heart")
        spear = self.play(self.p, "spear")
        for suit in ("spade", "heart"):
            cost = self.give(self.p, "slash", "club"), self.give(self.p, "slash", suit)
            self.game.play_action(self.p, Action("slash", cost, (self.q,), "spear"))
            self.assertIn(self.effect(self.p, spear, (1,), cost), self.packets)
        self.assertEqual(self.packets.count(self.effect(self.q, shield)), 2)
        self.assertEqual(self.q.hp, 6)

    def test_vine_protection_and_fire_are_different_effects(self):
        vine = self.play(self.q, "vine")
        self.play(self.p, "slash", self.q)
        for trick in ("archery_attack", "savage_assault"):
            self.play(self.p, trick)
        self.assertEqual(self.packets.count(self.effect(self.q, vine)), 3)
        self.assertEqual(self.q.hp, 8)
        self.play(self.p, "fire_slash", self.q)
        self.play(self.p, "thunder_slash", self.q)
        self.assertEqual(self.packets.count(self.effect(self.q, vine, params=(1, 0))), 1)
        self.assertEqual(self.q.hp, 5)

    def test_lion_caps_boosted_damage_and_heals_on_replacement(self):
        lion = self.play(self.q, "silver_lion")
        blade = self.play(self.p, "guding_blade")
        self.play(self.p, "slash", self.q)
        self.assertIn(self.effect(self.p, blade, (1,)), self.packets)
        self.assertEqual(self.q.hp, 7)
        self.game.damage(None, self.q, 1)
        self.assertEqual(self.packets.count(self.effect(self.q, lion)), 1)
        self.play(self.q, "vine")
        self.assertEqual(self.packets.count(self.effect(self.q, lion)), 2)
        self.assertEqual(self.q.hp, 7)
        self.assertIn(lion, self.game.discard)

    def test_stealing_lion_uses_original_owner_but_discarding_it_from_hand_is_silent(self):
        lion = self.play(self.q, "silver_lion")
        self.q.hp = 5
        self.play(self.p, "snatch", self.q)
        self.assertIn(lion, self.p.hand)
        self.assertEqual(self.q.hp, 6)
        self.assertIn((21216, struct.pack("<BbBHI", 1, 6, 1, SPELL["silver_lion"], 0)), self.packets)
        self.p.hp = 3
        self.game.discard_batch(self.p, [lion])
        self.assertEqual(self.p.hp, 3)
        self.assertEqual(self.packets.count(self.effect(self.q, lion)), 1)
        self.assertNotIn(self.effect(self.p, lion), self.packets)

    def test_axe_batch_sends_lion_before_removing_it(self):
        axe = self.play(self.p, "axe")
        lion = self.play(self.p, "silver_lion")
        cost = self.give(self.p, "peach")
        self.p.hp = 6
        self.give(self.q, "jink")
        self.q.controller = lambda g, p, prompt, opts, optional, ctx: opts[0]
        self.script(((21217, SPELL["axe"]), self.effect(self.p, axe, cards=(cost, lion))))
        self.play(self.p, "slash", self.q)
        index = self.packets.index(self.effect(self.p, lion))
        moved = [(i, wire.MOVE.unpack_from(data)) for i, (mid, data) in enumerate(self.packets)
                 if mid == 21209 and data[:2] == bytes((EQUIP, DISCARD))]
        self.assertEqual(len(moved), 1)
        self.assertLess(index, moved[0][0])
        self.assertEqual(moved[0][1][6:8], (0, SPELL["axe"]))
        self.assertEqual((self.p.hp, self.q.hp), (7, 7))

    def test_ganlu_finishes_swap_before_xuanfeng_can_discard_equipment(self):
        lion = self.play(self.q, "silver_lion")
        bow = self.play(self.q, "kylin_bow")
        vine = self.play(self.t, "vine")
        fan = self.play(self.t, "fan")
        self.q.hp = self.t.hp = 6
        self.q.skills.add("xuanfeng")
        prompts = []

        def react(g, p, prompt, opts, optional, ctx):
            if prompt == "xuanfeng":
                prompts.append(ctx["again"])
                return None if ctx["again"] else self.t
            if prompt == "choose_card":
                self.assertIn(bow, opts)
                return bow
            return decline(g, p, prompt, opts, optional, ctx)

        self.q.controller = react
        self.game.play_action(self.p, Action("@ganlu", targets=(self.q, self.t)))
        self.assertEqual(prompts, [False, True])
        self.assertEqual(self.q.equip, {"armor": vine, "weapon": fan})
        self.assertEqual(self.t.equip, {"armor": lion})
        self.assertIn(bow, self.game.discard)
        self.assertEqual((self.q.hp, self.t.hp), (7, 6))
        self.assertEqual(self.packets.count(self.effect(self.q, lion)), 1)
        self.assertEqual(self.match.positions[lion], (EQUIP, 2))

    def test_qinggang_ignores_only_the_slash_target_armor(self):
        sword = self.play(self.p, "qinggang_sword")
        lion = self.play(self.q, "silver_lion")
        vine = self.play(self.t, "vine")
        self.q.chained = self.t.chained = True
        self.p.turn["drank"] = True
        self.play(self.p, "fire_slash", self.q)
        self.assertIn(self.effect(self.p, sword, (1,)), self.packets)
        self.assertNotIn(self.effect(self.q, lion), self.packets)
        self.assertIn(self.effect(self.t, vine, params=(1, 0)), self.packets)
        self.assertEqual((self.q.hp, self.t.hp), (6, 5))

    def test_armor_negation_does_not_emit_spurious_triggers(self):
        vine = self.play(self.q, "vine")
        self.p.turn["xianzhen"] = self.q
        self.play(self.p, "archery_attack")
        self.p.turn.clear()
        self.p.turn["wuqian"] = {self.q}
        self.play(self.t, "slash", self.q)
        self.assertNotIn(self.effect(self.q, vine), self.packets)
        self.assertEqual(self.q.hp, 6)

    def test_chain_back_to_attacker_does_not_request_a_self_duel(self):
        self.p.skills.update(("lieren", "pojun"))
        self.give(self.p, "peach")
        self.p.chained = self.q.chained = True
        self.script(((21217, SPELL["pojun"]), (21219, struct.pack("<BH", 0, 2))))
        self.play(self.p, "fire_slash", self.q)
        self.assertEqual((self.p.hp, self.q.hp), (7, 7))
        self.assertEqual(len(self.p.hand), 1)

    def test_fan_accepts_empty_confirmation_and_pays_for_one_slash(self):
        fan = self.play(self.p, "fan")
        self.play(self.q, "vine")
        self.script(((21217, SPELL["fan"]), self.effect(self.p, fan)))
        slash = self.play(self.p, "slash", self.q)
        self.assertEqual(self.packets.count(self.effect(self.p, fan, (1,), (slash,))), 1)
        self.assertEqual(self.game.discard.count(slash), 1)
        self.assertEqual(self.q.hp, 6)

    def test_blade_followup_is_a_use_card_reply(self):
        blade = self.play(self.p, "blade")
        extra = self.give(self.p, "thunder_slash")
        self.give(self.q, "jink")
        self.q.controller = lambda g, p, prompt, opts, optional, ctx: opts[0]
        reply = 21210, struct.pack("<BHBBB", 0, wire.card_id(extra), 1, 0, 1)
        self.script(((21217, SPELL["blade"]), reply))
        self.play(self.p, "slash", self.q)
        self.assertIn(self.effect(self.p, blade, (1,)), self.packets)
        self.assertEqual(self.q.hp, 7)
        self.assertEqual(self.game.discard.count(extra), 1)

    def test_kylin_and_ice_sword_hand_and_equipment_picker(self):
        for name, kind in (("kylin_bow", 10), ("ice_sword", 2)):
            weapon = self.play(self.p, name)
            horse = self.play(self.q, "chitu" if kind == 10 else "dayuan")
            ids = [wire.card_id(horse)]
            if kind == 2:
                hand = self.give(self.q, "peach")
                ids.append(0)
            moves = [((21215, kind), (21209, wire.MOVE.pack(0, 0, 0, 0, 0, 0, 0, 0, 1, 1)
                                      + wire.words([card_id]))) for card_id in ids]
            self.script(((21217, SPELL[name]), self.effect(self.p, weapon)), *moves)
            self.play(self.p, "slash", self.q)
            self.assertIn(self.effect(self.p, weapon, (1,)), self.packets)
            self.assertIn(horse, self.game.discard)
            if kind == 2:
                self.assertIn(hand, self.game.discard)
            self.assertEqual(self.q.hp, 7)

    def test_double_sword_discard_precedes_the_armor_check(self):
        sword = self.play(self.q, "double_sword")
        self.q.female = True
        self.q.controller = lambda g, p, prompt, opts, optional, ctx: opts[0]
        self.play(self.p, "vine")
        hand = self.give(self.p, "peach")
        move = wire.MOVE.pack(HAND, DISCARD, 0, NONE, POSITION, POSITION, 0, 0, 1, 1)
        self.script(((21215, 5), (21209, move + wire.words([wire.card_id(hand)]))))
        self.play(self.q, "slash", self.p)
        self.assertIn(self.effect(self.q, sword, (0,)), self.packets)
        self.assertIn(hand, self.game.discard)
        self.assertEqual(self.p.hp, 8)

    def test_bazhen_and_physical_diagram_use_distinct_dialogs(self):
        self.p.skills.add("bazhen")
        self.script(((21215, 21), (21220, wire.option_packet(0, 0, SPELL["bazhen"], [1]))))
        for physical in (False, True):
            if physical:
                armor = self.play(self.p, "eight_diagram")
                self.script(((21217, SPELL["eight_diagram"]), self.effect(self.p, armor)))
            judge = next(c for c in self.game.pile if self.p.red(c))
            self.game.pile.remove(judge)
            self.game.pile.append(judge)
            self.play(self.q, "slash", self.p)
            self.assertEqual(self.p.hp, 8)
            self.assertIn((21220, wire.option_packet(0, 7, SPELL["eight_diagram"],
                                                     [1, wire.card_id(judge)])), self.packets)
        self.assertIn(self.effect(self.p, armor), self.packets)

    def test_declining_bazhen_leaves_a_regular_jink_available(self):
        self.p.skills.add("bazhen")
        jink = self.give(self.p, "jink")
        self.script(((21215, 21), (21220, wire.option_packet(0, 0, SPELL["bazhen"], [0]))),
                    ((21215, 7), (21210, struct.pack("<BHBB", 0, wire.card_id(jink), 0, 0))))
        self.play(self.q, "slash", self.p)
        self.assertIn(jink, self.game.discard)
        self.assertEqual(self.p.hp, 8)
        self.assertFalse(any(mid == 21212 for mid, _ in self.packets))

    def test_last_card_halberd_resolves_extra_targets_once(self):
        weapon = self.play(self.p, "halberd")
        slash = self.give(self.p, "slash")
        targets = tuple(self.game.players[1:4])
        a = next(a for a in legal_actions(self.game, self.p) if a.cards == (slash,) and a.targets == targets)
        self.game.play_action(self.p, a)
        self.assertEqual(self.packets.count(self.effect(self.p, weapon, (1, 2, 3))), 1)
        self.assertEqual([q.hp for q in targets], [7, 7, 7])

    def test_collateral_allows_halberd_extras_and_keeps_damage_card_for_jianxiong(self):
        weapon = self.play(self.p, "halberd")
        slash = self.give(self.p, "slash")
        self.q.skills.add("jianxiong")
        self.q.controller = lambda g, p, prompt, opts, optional, ctx: True if prompt == "jianxiong" else None
        reply = struct.pack("<BHBBBB", 0, wire.card_id(slash), 2, 0, 2, 1)
        self.script(((21215, 8), (21210, reply)))
        self.play(self.t, "collateral", self.p, self.q)
        self.assertIn(self.effect(self.p, weapon, (1, 2)), self.packets)
        self.assertIn(slash, self.q.hand)
        self.assertEqual((self.q.hp, self.t.hp), (7, 7))
        self.assertEqual(self.p.used["slash"], 0)

    def test_luanwu_submits_card_and_nearest_target_together(self):
        weapon = self.play(self.p, "spear")
        cards = self.give(self.p, "peach"), self.give(self.p, "jink")
        self.q.skills.add("luanwu")
        self.script(((21215, 8), self.effect(self.p, weapon, (1,), cards)))
        self.game.play_action(self.q, Action("@luanwu"))
        self.assertEqual(self.p.hp, 8)
        self.assertEqual(self.q.hp, 7)
        self.assertEqual(self.t.hp, 7)
        self.assertEqual(self.p.used["slash"], 0)
        self.assertEqual(self.packets.count(self.effect(self.p, weapon, (1,), cards)), 1)
        self.assertIn((21252, struct.pack("<B?HBi", 1, True, SPELL["luanwu"], 1, 1)), self.packets)

    def test_requested_slash_must_include_a_required_player(self):
        self.play(self.p, "halberd")
        self.give(self.p, "slash")
        for reason in ("luanwu", "tiaoxin_slash", "collateral", "blade"):
            opts = list(legal_actions(self.game, self.p, requested=reason, target=self.q))
            self.assertIn((self.q, self.t), [a.targets for a in opts])
            self.assertNotIn((self.t,), [a.targets for a in opts])

    def test_hulao_use_and_recast_are_selected_in_the_original_card_packet(self):
        self.setUp("04_1v3")
        for recast in (False, True):
            card = self.give(self.p, "axe" if recast else "spear")
            body = struct.pack("<BHBB", 0, wire.card_id(card), 0, int(recast)) + bytes([1] if recast else [])
            self.script(((21214, 1), (21210, body)))
            a = self.game.choose(self.p, "play", legal_actions(self.game, self.p), True)
            self.game.play_action(self.p, a)
            self.assertIn((21210, body), self.packets)
            self.assertTrue(self.p.wearing("spear"))
            self.assertEqual(len(self.p.hand), int(recast))
            self.assertEqual(card in self.game.discard, recast)
