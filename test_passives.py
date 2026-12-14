"""Locked and awakening skills, including packets consumed by TableGameArea."""

import struct
import unittest

from chibi import Action, Game, game_protocol as wire
from chibi.actions import legal_actions, responses
from chibi.cards import basic
from chibi.match import DISCARD, HAND, Match
from chibi.wire_ids import GENERAL, SPELL


def decline(game, p, prompt, opts, optional, context):
    return None if optional else opts[0]


class PassiveTest(unittest.TestCase):
    def setUp(self):
        self.g = Game(seed=10)
        for i in range(self.g.capacity):
            self.g.ready(self.g.join(str(i), decline))
        self.g.assign_roles()
        self.p, self.q, self.r, self.s, self.t = self.g.players
        for p in self.g.players:
            self.g.set_general(p, "caocao", True)
            p.skills.clear()
        self.g.current = self.p
        self.packets = []
        self.on_prompt = None
        self.dialogs = None
        self.m = Match(self.g, {0: self}, 1)
        self.m.revealed = True
        self.m.delay_seconds = lambda low, high: 0
        self.g.observer = self.m.event
        self.m.sync()
        self.packets.clear()

    def send(self, mid, data):
        self.packets.append((mid, data))
        if self.dialogs is not None and mid in (21215, 21217):
            self.assertTrue(self.dialogs, (mid, data))
            expected, response, body = self.dialogs.pop(0)
            params = struct.unpack("<IBBBHHI" if mid == 21215 else "<IBBBHH", data)
            self.assertEqual((mid, *params[1:]), expected)
            self.m.submit(params[1], response, body)
        if self.on_prompt and mid == 21215 and data[4] == 0:
            _, seat, target, source, spell, kind, param = struct.unpack("<IBBBHHI", data)
            self.on_prompt(spell, kind, target, source, param)

    def give(self, p, name=None, suit=None):
        card = next(c for c in self.g.pile if (not name or c.name == name) and (not suit or c.suit == suit))
        self.g.pile.remove(card)
        p.hand.append(card)
        self.m.sync()
        return card

    def use(self, p, name, *targets, suit=None):
        c = self.give(p, name, suit)
        self.g.play_action(p, Action(name, (c,), targets))
        return c

    def spells(self, skill):
        return [a for mid, data in self.packets if mid == 21212
                and (a := wire.decode(mid, data)).spell == SPELL[skill]]

    def hp_updates(self):
        return [struct.unpack("<BbBHI", data) for mid, data in self.packets if mid == 21216]

    def reply_cards(self, *cards):
        ids = [wire.card_id(c) for c in cards]
        packet = wire.MOVE.pack(HAND, DISCARD, 0, 255, 0, 0, 0, 0, len(ids), len(ids))
        self.m.submit(0, 21209, packet + wire.words(ids))

    def test_yizhong_on_black_slashes_only_without_armor(self):
        self.g.set_general(self.q, "yujin", True)
        self.use(self.p, "slash", self.q, suit="club")
        self.use(self.p, "thunder_slash", self.q, suit="spade")
        self.assertEqual(self.q.hp, 4)
        self.assertEqual(self.packets.count((21212, wire.spell_packet(1, 417, GENERAL["yujin"]))), 2)
        self.use(self.p, "slash", self.q, suit="diamond")
        basic.slash(self.g, self.p, self.q, Action("slash", skill="shensu"))
        self.use(self.q, "silver_lion")
        self.use(self.p, "slash", self.q, suit="spade")
        self.assertEqual((self.q.hp, len(self.spells("yizhong"))), (1, 2))

    def test_roulin_and_wushuang_follow_actual_attacker_and_defender(self):
        self.g.set_general(self.q, "dongzhuo", True)
        self.p.female = True
        for attacker, defender in ((self.q, self.p), (self.p, self.q)):
            for _ in range(2):
                self.give(defender, "jink")
            defender.controller = lambda g, p, key, opts, opt, ctx: opts[0]
            basic.slash(self.g, attacker, defender, Action("slash"))
            self.assertEqual((defender.hp, defender.hand), (defender.max_hp, []))
        self.assertEqual([(a.seat, a.targets) for a in self.spells("roulin")], [(1, (0,))] * 2)
        self.r.skills.add("wushuang")
        self.give(self.r, "slash")
        self.r.controller = self.p.controller
        self.give(self.p, "slash")
        self.use(self.p, "duel", self.r)
        self.assertEqual(self.p.hp, self.p.max_hp - 1)
        self.assertEqual([a.seat for a in self.spells("wushuang")], [2])

    def test_savage_assault_immunity_source_and_capture(self):
        self.g.set_general(self.r, "menghuo", True)
        self.g.set_general(self.s, "zhurong", True)
        self.g.set_general(self.t, "jiaxu", True)
        c = self.use(self.p, "savage_assault")
        self.assertEqual([q.lost for q in self.g.players], [0, 1, 0, 0, 0])
        self.assertIn(("damage", self.r.nickname, self.q.nickname, 1, "normal"), self.g.history)
        self.assertIn(c, self.s.hand)
        for seat, skill in ((2, "huoshou"), (3, "juxiang"), (4, "weimu")):
            self.assertEqual([a.seat for a in self.spells(skill)], [seat])

    def test_zhichi_blocks_slash_and_instant_tricks_outside_own_turn(self):
        self.g.set_general(self.q, "chengong", True)
        self.g.damage(self.p, self.q)
        self.use(self.p, "slash", self.q)
        self.use(self.p, "duel", self.q)
        self.use(self.p, "indulgence", self.q)
        self.assertEqual((self.q.lost, len(self.spells("zhichi"))), (1, 3))
        self.assertIn("indulgence", self.q.delayed)
        self.q.turn.clear()
        self.g.current = self.q
        self.g.damage(self.p, self.q)
        self.assertFalse(self.q.turn.get("zhichi"))

    def test_xiangle_and_enyuan_human_cards_follow_skill_owner(self):
        self.g.set_general(self.p, "shenguanyu", True)
        self.g.set_general(self.q, "liushan", True)
        self.g.set_general(self.r, "fazheng", True)
        self.p.controller = self.m.choose
        heart = self.give(self.p, "ex_nihilo")
        # XiangLeCardSelector accepts a heart trick as a basic card for WuShen.
        answers = []
        def answer(spell, kind, target, source, param):
            answers.append((spell, kind, target, source))
            self.reply_cards(heart)
        self.on_prompt = answer
        self.use(self.p, "slash", self.q)
        self.assertIn(heart, self.g.discard)
        self.assertEqual(self.q.lost, 1)
        self.use(self.p, "slash", self.q)
        self.assertEqual(self.q.lost, 1)
        heart = self.give(self.p, suit="heart")
        self.g.damage(self.p, self.r, 2)
        self.assertIn(heart, self.r.hand)
        self.g.heal(self.r, 2, self.p)
        self.assertEqual(len(self.p.hand), 2)
        self.assertEqual(answers, [(127, 24, 1, 1), (407, 3, 2, 2)])
        self.assertEqual([a.seat for a in self.spells("xiangle")], [1, 1])
        self.assertEqual([a.seat for a in self.spells("enyuan")], [2, 2])

    def test_jiuyuan_and_wansha_restrict_rescue(self):
        self.g.set_general(self.p, "sunquan", True)
        self.q.kingdom = "wu"
        self.q.controller = lambda g, p, k, opts, opt, ctx: opts[0]
        self.p.hp = 1
        self.give(self.q, "peach")
        self.g.damage(self.r, self.p)
        self.assertEqual((self.p.hp, self.spells("jiuyuan")[0].targets), (2, (1,)))
        self.g.set_general(self.r, "jiaxu", True)
        self.g.current = self.r
        self.s.role = "loyalist"
        self.s.hp = 1
        saved = self.give(self.q, "peach")
        self.g.damage(self.r, self.s)
        self.assertFalse(self.s.alive)
        self.assertIn(saved, self.q.hand)
        self.assertEqual([a.seat for a in self.spells("wansha")], [2])

    def test_qinyin_human_choice_source_and_enyuan_after_heal(self):
        self.g.set_general(self.p, "shenzhouyu", True)
        self.g.set_general(self.q, "fazheng", True)
        self.p.controller = self.m.choose
        self.p.hp -= 1
        self.q.hp -= 1
        for heal in (1, 0):
            self.g.emit("phase", self.p, phase="discard")
            cards = [self.give(self.p, "slash") for _ in range(2)]
            self.g.discard_batch(self.p, cards)
            self.packets.clear()
            self.dialogs = [
                ((21217, 0, 0, 0, 0, 305), 21212, wire.spell_packet(0, 305, GENERAL["shenzhouyu"])),
                ((21215, 0, 0, 0, 305, 24, 0), 21220, wire.option_packet(0, 16, 305, [heal])),
            ]
            self.g.emit("discarded", self.p, cards=cards)
            self.assertFalse(self.dialogs)
            self.assertIn((21220, wire.option_packet(0, 16, 305, [heal])), self.packets)
            self.assertEqual(len(self.p.hand), 1)
            if heal:
                self.assertEqual(self.hp_updates(), [(0, self.p.max_hp, 0, 305, 0), (1, 3, 0, 305, 0)])
                self.assertEqual([a.targets for a in self.spells("enyuan")], [(0,)])
                self.assertLess(max(i for i, (mid, _) in enumerate(self.packets) if mid == 21216),
                                max(i for i, (mid, _) in enumerate(self.packets) if mid == 21212))
            else:
                self.assertFalse(self.spells("enyuan"))
                self.assertEqual(self.hp_updates(), [(i, p.hp, 0, 305, 16) for i, p in enumerate(self.g.players)])
            self.assertEqual(self.m.cause, 0)

    def test_buyi_human_self_and_hidden_hands_after_fire_attack(self):
        self.g.set_general(self.p, "wuguotai", True)
        self.p.controller = self.m.choose
        fire = SPELL["fire_attack"]
        self.m.cause, self.m.source = fire, 4
        for seat, dying in enumerate((self.p, self.q)):
            dying.hp = 1
            card = self.give(dying, "duel")
            card_id = wire.card_id(card)
            self.packets.clear()
            self.dialogs = [
                ((21217, 0, seat, 4, fire, 413), 21212, wire.spell_packet(0, 413, GENERAL["wuguotai"])),
                ((21215, 0, seat, 0, 413, 3, 0), 21209,
                 wire.MOVE.pack(0, 0, 0, 0, 0, 0, 0, 0, 1, 1) + wire.words([0 if seat else card_id])),
            ]
            self.g.damage(self.t, dying, nature="fire", action=Action("fire_attack"))
            self.assertFalse(self.dialogs)
            self.assertEqual(self.hp_updates(), [(seat, 0, 4, fire, 2), (seat, 1, 0, 413, 0)])
            moves = [wire.MOVE.unpack_from(data) for mid, data in self.packets if mid == 21209]
            self.assertEqual([(m[:4], m[6:8]) for m in moves],
                             [((HAND, HAND, seat, seat), (seat, 413)),
                              ((HAND, DISCARD, seat, 255), (0, 413))])
            self.assertIn(card, self.g.discard)
            self.assertEqual(self.m.cause, fire)

    def test_leiji_chain_uses_its_skill_without_replacing_slash(self):
        self.p.skills.add("leiji")
        self.p.controller = lambda g, p, key, opts, opt, ctx: self.q if key == "leiji" else None
        self.q.chained = self.r.chained = True
        judge = next(c for c in self.g.pile if c.suit == "spade")
        self.g.pile.remove(judge)
        self.g.pile.append(judge)
        self.m.cause = SPELL["slash"]
        self.g.emit("responded", self.p, action=Action("jink"))
        self.assertEqual(self.hp_updates(),
                         [(1, 2, 0, SPELL["leiji"], 4), (2, 2, 0, SPELL["leiji"], 12)])
        self.assertEqual(self.m.cause, SPELL["slash"])

    def test_kuanggu_and_yicong_only_when_effective(self):
        self.g.set_general(self.p, "weiyan", True)
        self.g.set_general(self.q, "gongsunzan", True)
        self.g.damage(self.p, self.q)
        self.assertFalse(self.spells("kuanggu"))
        self.assertFalse(self.spells("yicong"))
        self.p.hp = 2
        self.g.damage(self.p, self.q, 2)
        self.assertEqual((self.p.hp, self.q.hp, self.g.distance(self.p, self.q)), (4, 1, 2))
        self.g.heal(self.q, 2)
        self.assertEqual([a.seat for a in self.spells("kuanggu")], [0])
        self.assertEqual([a.seat for a in self.spells("yicong")], [1, 1])
        self.assertEqual(self.g.distance(self.p, self.q), 1)

    def test_death_skills_remove_killer_cards_or_skills(self):
        self.g.set_general(self.q, "masu", True)
        self.g.set_general(self.r, "caiwenji", True)
        self.g.set_general(self.s, "guanyu", True)
        self.r.role = self.q.role = "loyalist"
        self.t.role = "rebel"
        self.give(self.s, "slash")
        self.g.kill(self.q, self.s)
        self.assertFalse(self.s.cards)
        self.g.kill(self.r, self.s)
        self.assertFalse(self.s.skills)
        self.assertEqual(self.s.marks["duanchang"], 1)
        for skill, seat in (("huilei", 1), ("duanchang", 2)):
            self.assertEqual([(a.seat, a.targets) for a in self.spells(skill)], [(seat, (3,))])

    def test_kuangbao_and_wumou_include_counterspell_exclude_recast(self):
        self.g.set_general(self.p, "shenlubu", True)
        self.g.emit("initial", self.p)
        self.g.damage(self.p, self.q, 2)
        self.g.damage(self.q, self.p)
        self.assertEqual((self.p.marks["wrath"], len(self.spells("kuangbao"))), (5, 3))
        self.p.controller = self.m.choose
        def answer(spell, kind, target, source, param):
            self.assertEqual((spell, kind), (313, 24))
            self.m.submit(0, 21220, wire.option_packet(0, 16, spell, [1]))
        self.on_prompt = answer
        self.use(self.p, "iron_chain")
        self.use(self.p, "indulgence", self.q)
        self.g.resolve_response(self.p, Action("nullification", (self.give(self.p, "nullification"),)))
        self.assertEqual((self.p.marks["wrath"], len(self.spells("wumou"))), (4, 1))
        self.p.marks["wrath"] = 0
        self.use(self.p, "ex_nihilo")
        self.assertEqual((self.p.lost, len(self.spells("wumou"))), (2, 2))

    def test_wuhun_tie_uses_dead_player_choice_and_judgment(self):
        self.g.set_general(self.p, "shenguanyu", True)
        self.g.lord = self.t
        self.p.role, self.q.role, self.r.role = "loyalist", "rebel", "rebel"
        self.g.damage(self.q, self.p, 2)
        self.g.damage(self.r, self.p, 2)
        self.assertEqual([q.marks["nightmare"] for q in (self.q, self.r)], [2, 2])
        self.p.controller = self.m.choose
        def answer(spell, kind, target, source, param):
            self.assertEqual((spell, kind), (302, 24))
            self.m.submit(0, 21220, wire.option_packet(0, 0, 0, [2]))
        self.on_prompt = answer
        judge = next(c for c in self.g.pile if c.name == "slash")
        self.g.pile.remove(judge)
        self.g.pile.append(judge)
        self.g.kill(self.p, None)
        self.assertFalse(self.r.alive)
        self.assertTrue(self.q.alive)
        self.assertEqual(self.q.marks["nightmare"], 0)
        self.assertEqual([a.targets for a in self.spells("wuhun")], [(1,), (2,), (2,)])

    def test_awakening_publishes_count_and_new_skills_once(self):
        for seat, general, skill, gained, delta in (
            (0, "liushan", "ruoyu", ("jijiang",), 1),
            (1, "sunce", "hunzi", ("yingzi", "yinghun"), -1),
            (2, "jiangwei", "zhiji", ("guanxing",), -1),
            (3, "dengai", "zaoxian", ("jixi",), -1),
        ):
            with self.subTest(skill=skill):
                p = self.g.players[seat]
                self.g.set_general(p, general, True)
                p.hp = 1
                old = p.max_hp
                if skill == "zaoxian":
                    p.piles["fields"].extend(self.g.take_many(3))
                self.m.sync()
                for _ in range(2):
                    self.g.emit("phase", p, phase="start")
                self.assertEqual(p.max_hp, old + delta)
                self.assertEqual(self.hp_updates().count((seat, old + delta, seat, SPELL[skill], 32)), 1)
                self.assertEqual([a.seat for a in self.spells(skill)], [seat])
                spent = struct.pack("<B?HBi", seat, True, SPELL[skill], 1, 1)
                self.assertEqual(self.packets.count((21252, spent)), 1)
                for new in gained:
                    self.assertTrue(p.has(new))
                    packet = struct.pack("<B?HBi", seat, False, 1, 1, SPELL[new])
                    self.assertIn((21252, packet), self.packets)

    def test_zhiji_human_draw_option_is_two(self):
        self.g.set_general(self.p, "jiangwei", True)
        self.p.hp = 1
        def answer(spell, kind, target, source, param):
            self.assertEqual((spell, kind), (126, 24))
            self.m.submit(0, 21220, wire.option_packet(0, 16, 126, [2]))
        self.on_prompt = answer
        self.p.controller = lambda g, p, key, opts, opt, ctx: (
            self.m.choose(g, p, key, opts, opt, ctx) if key == "zhiji_recover" else None
        )
        self.g.emit("phase", self.p, phase="start")
        self.assertEqual((self.p.hp, len(self.p.hand)), (1, 2))
        self.assertEqual(len(self.spells("zhiji")), 1)

    def test_yongsi_human_discard_and_weidi(self):
        self.g.set_general(self.p, "yuanshu", True)
        self.g.set_general(self.q, "yuanshu", True)
        self.p.skills.add("hujia")
        self.g.emit("initial", self.q)
        self.assertEqual([a.seat for a in self.spells("weidi")], [1])
        self.assertEqual(self.g.emit("draw_count", self.p, amount=2)["amount"], 4)
        self.g.select_discards = self.m.select_discards
        cards = [self.give(self.p, "slash") for _ in range(3)]
        def answer(spell, kind, target, source, param):
            self.assertEqual((spell, kind, source), (202, 2, 0))
            self.reply_cards(cards[param])
        self.on_prompt = answer
        self.g.emit("phase", self.p, phase="discard")
        self.assertEqual(self.p.hand, cards[:1])
        self.assertEqual([a.seat for a in self.spells("yongsi")], [0, 0])

    def test_weimu_qianxun_and_kongcheng_target_checks_are_silent(self):
        self.g.set_general(self.q, "luxun", True)
        self.g.set_general(self.r, "jiaxu", True)
        self.g.set_general(self.s, "zhugeliang", True)
        self.give(self.q, "jink")
        self.give(self.r, "jink")
        self.give(self.p, "snatch")
        self.give(self.p, "indulgence")
        self.give(self.p, "duel", "spade")
        actions = list(legal_actions(self.g, self.p))
        self.assertFalse(any(self.q in a.targets for a in actions if a.name in ("snatch", "indulgence")))
        self.assertFalse(any(self.r in a.targets or self.s in a.targets for a in actions if a.name == "duel"))
        self.assertFalse(any(mid == 21212 for mid, _ in self.packets))
        self.give(self.s, "slash")
        self.g.discard_batch(self.s, self.s.hand[:])
        self.assertEqual([a.seat for a in self.spells("kongcheng")], [3])
        # A target can become ineligible between declaration and resolution.
        self.use(self.p, "indulgence", self.q)
        self.assertNotIn("indulgence", self.q.delayed)
        self.assertEqual([a.seat for a in self.spells("qianxun")], [1])

    def test_distance_hand_limit_and_hulao_passives(self):
        self.g.set_general(self.p, "yuanshao", True)
        self.g.set_general(self.q, "machao", True)
        self.g.set_general(self.r, "shencaocao", True)
        self.g.set_general(self.s, "huangyueying", True)
        self.g.set_general(self.t, "shenlvbu2", True)
        for p in (self.q, self.r):
            self.g.emit("initial", p)
        self.assertEqual(self.g.distance(self.q, self.r), 1)
        self.assertEqual(self.g.distance(self.p, self.r), 3)
        self.s.kingdom = "qun"
        self.p.hp = 1
        self.g.draw(self.p, 2)
        self.g.emit("phase", self.p, phase="discard")
        self.assertEqual(self.g.hand_limit(self.p), 3)
        self.use(self.s, "snatch", self.p)
        self.assertEqual(len(self.p.hand), 1)
        self.assertEqual(self.g.emit("draw_count", self.t, amount=2)["amount"], 4)
        self.assertEqual(self.g.hand_limit(self.t), self.t.hp + 2)
        self.use(self.t, "slash", self.q, self.s)
        for skill in ("mashu", "feiying", "xueyi", "qicai", "shenwei", "shenji"):
            self.assertEqual(len(self.spells(skill)), 1, skill)

    def test_jinjiu_uses_spell_details_but_wushen_is_rendered_by_use_card(self):
        self.g.set_general(self.p, "gaoshun", True)
        self.g.set_general(self.q, "shenguanyu", True)
        c = self.give(self.p, "analeptic")
        self.assertFalse(responses(self.g, self.p, ("analeptic",)))
        self.g.play_action(self.p, next(a for a in legal_actions(self.g, self.p)
                                        if a.name == "slash" and a.targets == (self.q,)))
        self.assertEqual([(a.cards, a.targets) for a in self.spells("jiejiu")], [((wire.card_id(c),), (1,))])
        heart = self.give(self.q, "peach", "heart")
        self.assertFalse(responses(self.g, self.q, ("peach",)))
        self.g.play_action(self.q, next(a for a in legal_actions(self.g, self.q)
                                        if a.name == "slash" and a.targets == (self.s,)))
        self.assertIn((21210, struct.pack("<BHBBB", 1, wire.card_id(heart), 1, 0, 3)), self.packets)
        self.assertFalse(self.spells("wushen"))

    def test_benghuai_human_max_hp_choice(self):
        self.g.set_general(self.p, "dongzhuo", True)
        self.p.controller = self.m.choose
        old = self.p.max_hp
        self.m.sync()
        self.packets.clear()
        def answer(spell, kind, target, source, param):
            self.assertEqual((spell, kind), (111, 24))
            self.m.submit(0, 21220, wire.option_packet(0, 16, spell, [int(self.p.max_hp == old)]))
        self.on_prompt = answer
        self.g.emit("phase", self.p, phase="finish")
        self.assertEqual((self.p.hp, self.p.max_hp), (old - 1, old - 1))
        self.g.emit("phase", self.p, phase="finish")
        self.assertEqual((self.p.hp, self.p.max_hp), (old - 2, old - 1))
        self.assertEqual(self.hp_updates(), [(0, old - 1, 0, 111, 32), (0, old - 2, 0, 111, 16)])
        self.assertEqual(len(self.spells("benghuai")), 2)

    def test_hujia_lord_and_ally_confirmations_repeat_for_wushuang(self):
        self.g.set_general(self.p, "caocao", True)
        self.g.set_general(self.q, "zhenji", True)
        self.g.set_general(self.r, "lubu", True)
        self.s.kingdom = self.t.kingdom = "wu"
        self.g.current = self.r
        self.m.clients[1] = self
        self.p.controller = self.q.controller = self.m.choose
        own = self.give(self.p, "jink")
        black = self.give(self.q, "slash", "club")
        ask = ((21217, 0, 0, 2, 1, 43), 21212, wire.spell_packet(0, 43, GENERAL["caocao"]))
        confirm = (21215, 1, 0, 0, 43, 17, 0)
        self.dialogs = [
            ask,
            (confirm, 21220, wire.option_packet(1, 3, 43, [1])),
            ((21215, 1, 0, 0, 43, 7, 0), 21212,
             wire.spell_packet(1, 46, GENERAL["zhenji"], [wire.card_id(black)])),
            ask,
            (confirm, 21220, wire.option_packet(1, 3, 43, [0])),
            ((21215, 0, 2, 2, 1, 7, 0), 21210, struct.pack("<BHBB", 0, wire.card_id(own), 0, 0)),
        ]
        self.use(self.r, "slash", self.p)
        self.assertFalse(self.dialogs)
        self.assertEqual([a.seat for a in self.spells("hujia")], [0, 0])
        self.assertEqual([a.seat for a in self.spells("qingguo")], [1])
        self.assertIn(own, self.g.discard)
        self.assertIn(black, self.g.discard)
        self.assertEqual(self.p.hp, self.p.max_hp)
        self.assertNotIn("hujia_blocked", self.p.turn)

    def test_jijiang_in_duel_then_fallback_after_refusal(self):
        self.g.set_general(self.p, "liubei", True)
        self.g.set_general(self.q, "zhaoyun", True)
        self.g.set_general(self.r, "lubu", True)
        self.g.current = self.r
        self.m.clients[1] = self
        self.p.controller = self.q.controller = self.m.choose
        own = self.give(self.p, "slash")
        jink = self.give(self.q, "jink")
        held = self.give(self.q, "slash")
        duel = (21215, 0, 2, 0, 8, 8, 0)
        help_request = (21215, 1, 2, 0, 32, 8, 0)
        summon = (duel, 21212, wire.spell_packet(0, 32, GENERAL["liubei"], targets=[2]))
        self.dialogs = [
            summon,
            (help_request, 21212, wire.spell_packet(1, 37, GENERAL["zhaoyun"], [wire.card_id(jink)], [2])),
            summon,
            (help_request, 21219, struct.pack("<BH", 1, 2)),
            (duel, 21210, struct.pack("<BHBBB", 0, wire.card_id(own), 1, 0, 2)),
        ]
        self.use(self.r, "duel", self.p)
        self.assertFalse(self.dialogs)
        self.assertEqual([a.seat for a in self.spells("jijiang")], [0, 0])
        self.assertEqual([a.seat for a in self.spells("longdan")], [1])
        self.assertEqual(self.q.hand, [held])
        self.assertIn(own, self.g.discard)
        self.assertIn(jink, self.g.discard)
        self.assertEqual((self.r.lost, self.p.lost), (1, 0))
        self.assertNotIn("jijiang_blocked", self.p.turn)
        self.assertNotIn("jijiang_failed", self.p.turn)

    def test_active_jijiang_keeps_supplied_slash_for_jianxiong(self):
        self.g.set_general(self.p, "liubei", True)
        self.g.set_general(self.q, "guanyu", True)
        self.r.skills.add("jianxiong")
        self.r.controller = lambda g, p, key, opts, opt, ctx: True if key == "jianxiong" else None
        self.m.clients[1] = self
        self.q.controller = self.m.choose
        red = self.give(self.q, "peach")
        self.dialogs = [
            ((21215, 1, 2, 0, 32, 8, 0), 21212, wire.spell_packet(1, 33, 2, [wire.card_id(red)], [2])),
        ]
        self.g.play_action(self.p, Action("slash", targets=(self.r,), skill="jijiang"))
        self.assertFalse(self.dialogs)
        self.assertIn((21220, wire.option_packet(0, 5, 32, [1, 1, 2])), self.packets)
        self.assertEqual(self.r.hand, [red])
        self.assertNotIn(red, self.g.discard)
        self.assertFalse(self.g.table)
