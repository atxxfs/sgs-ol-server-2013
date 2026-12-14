"""Round-trip AS3 play messages through a manual seat and the rule engine."""
import struct
import unittest
from types import SimpleNamespace

from chibi import game_protocol as wire
from chibi.actions import legal_actions
from chibi.cards import SLOTS
from chibi.engine import Game, Transfiguration
from chibi.generals import GENERALS, mountain
from chibi.match import HAND, Match
from chibi.model import Action
from chibi.wire_ids import GENERAL, SPELL


class ActiveSkillTest(unittest.TestCase):
    def setUp(self):
        self.g = Game("05p", 7)
        for _ in range(self.g.capacity):
            self.g.add_ai()
        self.g.assign_roles()
        self.p, self.q, self.t, self.u, self.v = self.g.players
        for who in self.g.players:
            self.g.set_general(who, "caocao", full=True)
            who.skills.clear()
            who.controller = lambda g, p, prompt, opts, optional, ctx: None if optional else opts[0]
        self.p.phase = "play"
        self.g.current = self.p
        self.m = Match(self.g, {0: self}, 1)
        self.m.revealed = True
        self.m.delay_seconds = lambda *_: 0
        self.g.observer = self.m.event
        self.g.select_skill_cost = self.m.select_skill_cost
        self.p.controller = self.m.choose
        self.packets = []
        self.replies = []
        self.m.sync()

    def send(self, mid, payload):
        self.packets.append((mid, payload))
        if ((mid in (21214, 21215, 21217) and payload[4] == 0)
                or (mid == 21224 and payload[0] == 1) or (mid == 21255 and payload[0] == 0)):
            self.assertTrue(self.replies, f"unexpected prompt {mid} {payload!r}")
            self.m.submit(0, *self.replies.pop(0))

    def give(self, who, name, suit=None, equip=False):
        card = next(c for c in self.g.pile if c.name == name and (not suit or c.suit == suit))
        self.g.pile.remove(card)
        if equip:
            who.equip[SLOTS[name]] = card
        else:
            who.hand.append(card)
        return card

    def request(self, skill, targets=(), cards=(), params=(0, 0), owner=0):
        # PubGsCUseSpell.Data writes DestSeatIDs before CardIDs, both uint16.
        ids = [*targets, *map(wire.card_id, cards)]
        header = struct.pack("<BBBIIHHHH", 0, len(targets), len(cards), *params, SPELL[skill],
                             owner, GENERAL[self.g.players[owner].general], 0)
        return 21212, header + struct.pack(f"<{len(ids)}H", *ids)

    def play(self, request, *followups):
        self.m.sync()
        self.packets.clear()
        self.replies = [request, *followups]
        action = self.g.choose(self.p, "play", legal_actions(self.g, self.p), True)
        self.assertIsNotNone(action)
        self.g.play_action(self.p, action)
        self.assertFalse(self.replies)
        self.assertIsNone(self.m.cost)
        return action

    def test_general_selection_and_god_kingdom(self):
        self.m.revealed = False
        self.g.general_pool = ("shencaocao", "caocao", "zhangfei", "zhouyu", "luxun")
        self.g.rng.shuffle = lambda pool: None
        general = GENERAL["shencaocao"]
        kingdom = wire.COUNTRY["shu"]
        self.replies = [(21225, struct.pack("<H", general)),
                        (21256, struct.pack("<BHB", 0, general, kingdom))]
        self.g.start()
        offer = next(body for mid, body in self.packets if mid == 21224)
        self.assertEqual(struct.unpack("<BIH", offer[:7]), (1, 1, 0))
        self.assertEqual(list(struct.iter_unpack("<H?", offer[7:])),
                         [(GENERAL[n], True) for n in ("caocao", "shencaocao", "zhangfei")])
        self.assertIn((21227, struct.pack("<BBHB", 1, 0, general, 5)), self.packets)
        self.assertIn((21255, b"\x00\x01"), self.packets)
        self.assertIn((21257, struct.pack("<BBHB", 1, 0, general, kingdom)), self.packets)
        self.assertEqual((self.p.general, self.p.kingdom, len(self.p.hand)), ("shencaocao", "shu", 4))
        self.assertFalse(self.replies)
        for mid, body, prompt, opts in (
            (21225, struct.pack("<H", GENERAL["zhouyu"]), "general", ("shencaocao", "caocao")),
            (21256, struct.pack("<BHB", 0, GENERAL["caocao"], 2), "kingdom", ("shu",)),
            (21256, struct.pack("<BHB", 0, general, 5), "kingdom", ("wei", "shu", "wu", "qun")),
        ):
            result = wire.match_reply(mid, wire.decode(mid, body), prompt, self.p, opts, False, self.m.seats, 0)
            self.assertIs(result, wire.INVALID)

    def test_hulao_second_form_replaces_general_and_skills(self):
        game = Game("04_1v3", 7)
        for _ in range(game.capacity):
            game.add_ai()
        game.assign_roles()
        match = Match(game, {0: self}, 1)
        game.observer = match.event
        game.start()
        self.packets.clear()
        with self.assertRaises(Transfiguration):
            game.damage(game.players[1], game.lord, 5)
        self.assertIn((21227, struct.pack("<BBHB", 1, 0, GENERAL["shenlvbu2"], 5)), self.packets)
        self.assertEqual(match.skills[0], {SPELL[s] for s in game.lord.skills})
        self.assertFalse(any(mid == 21252 and body[1:4] == b"\x00\x01\x00" for mid, body in self.packets))

    def test_huashen_acquisition_is_private_and_all_forms_have_a_tab(self):
        self.g.set_general(self.p, "zuoci", True)
        self.p.forms = []
        spectator = []
        observer = SimpleNamespace(send=lambda mid, data: spectator.append((mid, data)))
        self.m.viewers += ((1, observer),)
        mountain.acquire(self.g, self.p, 2)
        header = struct.pack("<B?HB", 0, False, 11, 2)
        self.assertIn((21252, header + struct.pack("<ii", *(GENERAL[n] for n in self.p.forms))), self.packets)
        self.assertIn((21252, header + bytes(8)), spectator)
        mountain.acquire(self.g, self.p, len(GENERALS))
        self.assertEqual(len(self.p.forms), len(set(self.p.forms)))
        self.assertTrue(all(GENERALS[n][1] in ("wei", "shu", "wu", "qun") and not GENERALS[n][4]
                            for n in self.p.forms))
        self.assertFalse(set(self.p.forms).intersection(q.general for q in self.g.players))
        self.packets.clear()
        mountain.acquire(self.g, self.p, 1)
        self.assertFalse(self.packets)

    def test_huashen_asks_before_reopening_and_syncs_changed_skill(self):
        self.g.set_general(self.p, "zuoci", True)
        self.p.forms = ["daqiao", "dengai", "liubei"]
        self.m.sync()
        self.packets.clear()
        skill = SPELL["huashen"]
        self.replies = [(21220, wire.option_packet(0, 0, skill, [GENERAL["dengai"], SPELL["tuntian"], 1]))]
        mountain.transform(self.g, self.p, True)
        self.assertEqual([mid for mid, data in self.packets if mid in (21215, 21217)], [21215])
        field = self.g.take()
        self.p.piles["fields"].append(field)
        self.m.sync()
        self.packets.clear()
        self.replies = [(21219, struct.pack("<BH", 0, 2))]
        mountain.transform(self.g, self.p)
        self.assertEqual([mid for mid, _ in self.packets], [21217])
        self.assertTrue(self.p.has("tuntian"))
        self.assertEqual(self.g.distance(self.p, self.t), 1)
        values = [GENERAL["daqiao"], SPELL["guose"], 3]
        wrong = wire.option_packet(0, 0, skill, [*values[:2], 1])
        self.assertIs(wire.match_reply(21220, wire.decode(21220, wrong), "huashen", self.p,
                                      (("daqiao", "guose"),), False, self.m.seats, 0), wire.INVALID)
        self.replies = [self.request("huashen"), (21220, wire.option_packet(0, 0, skill, values))]
        mountain.transform(self.g, self.p)
        self.assertFalse(self.replies)
        self.assertIn(field, self.g.discard)
        self.assertEqual(self.g.distance(self.p, self.t), 2)
        self.assertEqual(self.p.skills, {"xinsheng", "huashen", "guose"})
        self.assertEqual((self.p.kingdom, self.p.female), ("wu", True))
        self.assertIn((21252, struct.pack("<B?HBii", 0, True, skill, 2, *values[:2])), self.packets)
        for state, value in ((1, SPELL["guose"]), (2, SPELL["tuntian"]), (13, 3), (14, 2)):
            self.assertIn((21252, struct.pack("<B?HBi", 0, False, state, 1, value)), self.packets)

    def test_supported_active_skill_requests(self):
        # Cover each play-phase general skill in the supported client packages.
        # A fixed payment and target accompany each request, independent of the AI.
        p = self.p
        p.hp = self.q.hp = 2
        self.q.kingdom = "shu"
        self.t.skills.update(("suncezhiba", "huangtian"))
        self.give(self.q, "slash")
        self.give(self.t, "jink")
        self.give(self.q, "vine", equip=True)
        red = self.give(p, "jink", "heart")
        black = self.give(p, "slash", "spade")
        club = self.give(p, "slash", "club")
        red2 = self.give(p, "peach", "heart")
        diamond = self.give(p, "jink", "diamond")
        weapon = self.give(p, "spear")
        field = self.g.take()
        p.piles["fields"].append(field)
        p.marks["wrath"] = 6
        p.turn["shuangxiong"] = "heart"
        cases = {
            "rende": ((1,), (red, black)), "jijiang": ((1,), ()),
            "wusheng": ((1,), (red,)), "longdan": ((1,), (red,)),
            "zhiheng": ((), (red2,)), "fanjian": ((1,), ()),
            "qixi": ((1,), (black,)), "guose": ((1,), (diamond,)),
            "kurou": ((), ()), "qingnang": ((0,), (red,)),
            "lijian": ((1, 2), (red,)), "jieyin": ((1,), (red, black)),
            "huangtian": ((2,), (red,)), "guhuo": ((1,), (red,)),
            "qiangxi": ((1,), (weapon,)), "quhu": ((2,), ()),
            "tianyi": ((1,), ()), "lianhuan": ((2, 0), (club,)),
            "huoji": ((1,), (red,)), "shuangxiong": ((1,), (black,)),
            "luanji": ((), (red2, red)), "duanliang": ((2,), (black,)),
            "jiuchi": ((), (black,)), "luanwu": ((), ()), "dimeng": ((2, 1), ()),
            "tiaoxin": ((1,), ()), "zhiba": ((2,), ()),
            "zhijian": ((1,), (weapon,)), "jixi": ((1,), (field,)),
            "gongxin": ((1,), ()), "wuqian": ((2,), ()), "shenfen": ((), ()),
            "jiushi": ((), ()), "xianzhen": ((1,), ()), "mingce": ((1, 2), (black,)),
            "xuanhuo": ((2,), (red,)), "xinzhan": ((), ()),
            "ganlu": ((1, 0), ()), "jujian": ((3,), (red, black, club)),
        }
        for skill, (targets, cost) in cases.items():
            with self.subTest(skill=skill):
                p.skills = {skill}
                p.kingdom = "wu" if skill == "zhiba" else "qun"
                params = (1, 6) if skill == "guhuo" else (0, 0)
                owner = 2 if skill in ("huangtian", "zhiba") else 0
                mid, body = self.request(skill, targets, cost, params, owner)
                reply = wire.decode(mid, body)
                result = wire.match_reply(mid, reply, "play", p, tuple(legal_actions(self.g, p)),
                                          True, self.m.seats, 0)
                self.assertIsInstance(result, Action)
                self.assertEqual(wire.action_spell(result), SPELL[skill])
                if result.name.startswith("@"):
                    self.assertTrue(wire.valid_cost(self.g, p, result, reply.cards))

    def test_dimeng_reversed_targets_and_one_explicit_payment(self):
        self.p.skills.add("dimeng")
        left = self.give(self.q, "slash")
        right = [self.give(self.t, "jink") for _ in range(3)]
        keep = self.give(self.p, "peach")
        cost = [self.give(self.p, "slash"), self.give(self.p, "jink")]
        self.play(self.request("dimeng", [2, 1], cost))
        self.assertEqual((self.p.hand, self.q.hand, self.t.hand), ([keep], right, [left]))
        self.assertEqual(self.g.discard, cost)

    def test_jujian_zero_or_three_cards_no_extra_prompt(self):
        self.p.skills.add("jujian")
        self.p.hp -= 1
        cost = [self.give(self.p, name) for name in ("jink", "slash", "peach")]
        self.play(self.request("jujian", [1]))
        self.assertEqual((self.p.hand, self.q.hand, self.p.lost), (cost, [], 1))
        self.p.used.clear()
        self.play(self.request("jujian", [1], cost))
        self.assertEqual((self.g.discard, len(self.q.hand), self.p.lost), (cost, 3, 0))

    def bot_play(self, skill, *targets, prompts=()):
        self.q.controller = self.m.choose
        self.q.phase = "play"
        self.q.skills.add(skill)
        self.g.current = self.q
        self.m.sync()
        self.packets.clear()
        self.g.play_action(self.q, Action("@" + skill, targets=targets))
        self.assertEqual([mid for mid, _ in self.packets if mid in (21214, 21215, 21217)], list(prompts))
        first = next((mid, data) for mid, data in self.packets if mid in (21212, 21209))
        self.assertEqual(first[0], 21212)
        used = wire.decode(*first)
        self.assertEqual((used.seat, used.spell), (1, SPELL[skill]))
        return used.cards

    def test_bot_rende_keeps_valuable_cards_and_conceals_gifts(self):
        keep = self.give(self.q, "peach")
        gifts = [self.give(self.q, "slash") for _ in range(2)]
        self.assertEqual(self.bot_play("rende", self.t), ())
        self.assertEqual((self.q.hand, self.t.hand), ([keep], gifts))
        moves = [body for mid, body in self.packets if mid == 21209]
        self.assertEqual(sum(wire.MOVE.unpack_from(data)[-2] for data in moves), 2)
        for data in moves:
            self.assertEqual(wire.MOVE.unpack_from(data)[:4], (HAND, HAND, 1, 2))
            self.assertEqual(len(data), wire.MOVE.size)

    def test_bot_jujian_and_dimeng_pay_before_the_first_move(self):
        keep = self.give(self.q, "peach")
        paid = [self.give(self.q, "slash") for _ in range(3)]
        self.assertEqual(self.bot_play("jujian", self.t), tuple(map(wire.card_id, paid)))
        self.assertEqual((self.q.hand, len(self.t.hand)), ([keep], 3))
        paid = [self.give(self.q, "jink"), keep]
        other = self.give(self.u, "slash")
        self.assertEqual(self.bot_play("dimeng", self.t, self.u), tuple(map(wire.card_id, paid)))
        self.assertEqual((self.q.hand, self.t.hand, len(self.u.hand)), ([], [other], 3))

    def test_bot_zhijian_and_qiangxi_respect_target_and_distance(self):
        self.give(self.t, "vine", equip=True)
        keep = self.give(self.q, "eight_diagram")
        weapon = self.give(self.q, "spear")
        self.assertEqual(self.bot_play("zhijian", self.t), (wire.card_id(weapon),))
        self.assertIs(self.t.equip["weapon"], weapon)
        self.assertIn(keep, self.q.hand)
        self.g.clear(self.q, self.q.hand)
        weapon = self.give(self.q, "axe", equip=True)
        self.assertEqual(self.bot_play("qiangxi", self.u), ())
        self.assertEqual((self.q.lost, self.u.lost), (1, 1))
        self.assertIs(self.q.equip["weapon"], weapon)

    def test_bot_yeyan_pays_one_per_suit(self):
        keep = self.give(self.q, "peach", "heart")
        paid = [self.give(self.q, "slash", suit) for suit in wire.SUITS]
        self.assertEqual(self.bot_play("mediumyeyan", self.t), tuple(map(wire.card_id, paid)))
        self.assertEqual((self.q.hand, self.q.lost, self.t.lost), ([keep], 3, 2))

    def test_bot_xuanhuo_only_asks_to_take_and_forward(self):
        gift = self.give(self.q, "peach", "heart")
        keep = self.give(self.q, "slash", "spade")
        self.bot_play("xuanhuo", self.t, prompts=(21215, 21215))
        self.assertIn(keep, self.q.hand)
        self.assertEqual(sum(gift in p.hand for p in self.g.players), 1)

    def test_manual_qiangxi_can_pay_hp_even_with_weapon(self):
        self.p.skills.add("qiangxi")
        weapon = self.give(self.p, "spear")
        self.m.ai = lambda *_: self.fail("Real player supplied an explicit empty payment")
        self.play(self.request("qiangxi", [1]))
        self.assertEqual((self.p.hand, self.p.lost, self.q.lost), ([weapon], 1, 1))

    def test_standalone_rende_preserves_controller_decision(self):
        self.g.observer = self.g.select_skill_cost = None
        self.p.skills.add("rende")
        keep = self.give(self.p, "slash")
        gift = self.give(self.p, "peach")
        self.p.controller = lambda g, p, skill, opts, optional, ctx: None if optional else gift
        self.g.play_action(self.p, Action("@rende", targets=(self.t,)))
        self.assertEqual((self.p.hand, self.t.hand), ([keep], [gift]))

    def test_mingce_keeps_chosen_victim_and_payment(self):
        self.p.skills.add("mingce")
        keep = self.give(self.p, "slash")
        gift = self.give(self.p, "spear", equip=True)
        self.q.controller = lambda *args: True if args[2] == "mingce_slash" else None
        self.play(self.request("mingce", [1, 2], [gift]))
        self.assertEqual((self.p.hand, self.q.hand, self.t.lost), ([keep], [gift], 1))
        self.assertEqual(len([1 for mid, _ in self.packets if mid == 21212]), 1)

    def test_mingce_gift_of_defensive_horse_changes_range(self):
        self.p.skills.add("mingce")
        gift = self.give(self.p, "jueying", equip=True)
        other = self.give(self.p, "slash")
        opts = tuple(legal_actions(self.g, self.p))
        for card, valid in ((gift, True), (other, False)):
            mid, data = self.request("mingce", [1, 0], [card])
            reply = wire.decode(mid, data)
            result = wire.match_reply(mid, reply, "play", self.p, opts, True, self.m.seats, 0)
            self.assertEqual(result is not wire.INVALID, valid)

    def test_lijian_first_target_responds_and_cannot_be_empty_kongcheng(self):
        self.p.skills.add("lijian")
        cost = self.give(self.p, "jink")
        self.t.skills.add("kongcheng")
        self.assertFalse(any(a.name == "@lijian" and a.targets[0] is self.t
                             for a in legal_actions(self.g, self.p)))
        self.g.nullification_window = lambda *_: self.fail("Lijian cannot be nullified")
        self.play(self.request("lijian", [1, 2], [cost]))
        self.assertEqual((self.q.lost, self.t.lost), (1, 0))

    def test_jijiang_failed_target_only_and_no_empty_hand_halberd_bonus(self):
        self.p.skills.add("jijiang")
        self.give(self.p, "halberd", equip=True)
        self.u.kingdom = "shu"
        self.play(self.request("jijiang", [1]))
        targets = {a.targets for a in legal_actions(self.g, self.p) if a.skill == "jijiang"}
        self.assertEqual(targets, {(self.t,), (self.u,), (self.v,)})

    def test_xianzhen_distance_and_halberd_target_order(self):
        self.p.turn["xianzhen"] = self.t
        self.give(self.t, "jink")
        for name in ("snatch", "supply_shortage"):
            self.give(self.p, name)
            self.assertTrue(any(a.name == name and a.targets == (self.t,)
                                for a in legal_actions(self.g, self.p)))
        self.g.clear(self.p, self.p.hand)
        self.p.used["slash"] = 1
        self.give(self.p, "halberd", equip=True)
        card = self.give(self.p, "slash")
        opts = tuple(legal_actions(self.g, self.p))
        for targets, valid in (((2, 1, 4), True), ((1, 4), False), ((2, 2), False)):
            data = struct.pack("<BHBB", 0, wire.card_id(card), len(targets), 0) + bytes(targets)
            result = wire.match_reply(21210, wire.decode(21210, data), "play", self.p, opts,
                                      True, self.m.seats, 0)
            self.assertEqual(result is not wire.INVALID, valid)

    def test_jixi_and_wusheng_measure_distance_after_payment(self):
        self.p.skills.add("jixi")
        self.give(self.t, "jink")
        self.p.piles["fields"].append(self.g.take())
        self.assertFalse(any(a.skill == "jixi" and a.targets == (self.t,)
                             for a in legal_actions(self.g, self.p)))
        self.p.piles["fields"].clear()
        self.p.skills = {"wusheng"}
        self.give(self.p, "chitu", equip=True)
        targets = {a.targets for a in legal_actions(self.g, self.p) if a.skill == "wusheng"}
        self.assertEqual(targets, {(self.q,), (self.v,)})

    def test_yeyan_distributes_damage_and_pays_only_selected_hand_cards(self):
        self.g.set_general(self.p, "shenzhouyu", full=True)
        extra = self.give(self.p, "peach")
        cost = [self.give(self.p, "slash", s) for s in ("heart", "diamond", "club", "spade")]
        values = [2, 4, 1, 1, 2, 2, *map(wire.card_id, cost)]
        self.play(self.request("smallyeyan", [1, 2]), (21220, wire.option_packet(0, 0, 0, values)))
        self.assertEqual((self.p.lost, self.q.lost, self.t.lost), (3, 1, 2))
        self.assertEqual((self.p.hand, self.g.discard), ([extra], cost))
        self.assertFalse(any(a.name.endswith("yeyan") for a in legal_actions(self.g, self.p)))
