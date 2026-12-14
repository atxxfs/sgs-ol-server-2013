import struct
import unittest

from chibi import game_protocol as wire
from chibi.cards import deck
from chibi.cards import tricks
from chibi.actions import legal_actions
from chibi.engine import Game
from chibi.generals import GENERALS
from chibi.match import DISCARD, HAND, JUDGE, REMOVED, STACK, Match
from chibi.model import Action
from chibi.wire_ids import GENERAL, PHYSICAL, SPELL


class GameProtocolTest(unittest.TestCase):
    def setUp(self):
        self.game = Game("05p", 7)
        for _ in range(5):
            self.game.add_ai()
        self.game.start()
        self.p, self.q = self.game.players[:2]
        self.m = Match(self.game, {}, 5)
        self.seat = self.m.seats[self.p]

    def match(self, mid, payload, prompt, opts, optional=False):
        return wire.match_reply(mid, wire.decode(mid, payload), prompt, self.p, opts,
                                optional, self.m.seats, 0)

    def test_catalog_and_card_packets(self):
        self.assertEqual(set(GENERAL), set(GENERALS))
        self.assertEqual(len(set(GENERAL.values())), len(GENERAL))
        self.assertEqual(set(PHYSICAL), set(range(1, 161)))
        for c in deck():
            with self.subTest(card=c):
                action = Action(c.name, (c,), (self.q,))
                body = struct.pack("<BHBBB", self.seat, wire.card_id(c), 1, 0, self.m.seats[self.q])
                self.assertIs(self.match(21210, body, "play", [action]), action)
        for name, row in GENERALS.items():
            for skill in row[-1].split():
                self.assertGreater(SPELL[skill], 0, (name, skill))

    def test_active_cost_and_conversion(self):
        c = self.p.hand[0]
        cost = [wire.card_id(c)]
        skill = Action("@rende", targets=(self.q,))
        self.assertTrue(wire.valid_cost(self.game, self.p, skill, cost))
        self.assertFalse(wire.valid_cost(self.game, self.p, skill, cost * 2))
        self.assertFalse(wire.valid_cost(self.game, self.p, skill, [wire.card_id(self.q.hand[0])]))
        targets = [self.m.seats[self.q]]
        actions = [Action(n, (c,), (self.q,), "guhuo") for n in ("duel", "slash", "fire_slash")]
        for a in actions:
            body = wire.spell_packet(self.seat, SPELL["guhuo"], GENERAL[self.p.general],
                                     cost, targets, wire.claim(a))
            self.assertIs(self.match(21212, body, "play", actions), a)

    def test_selection_replies(self):
        card = self.p.hand[0]
        body = wire.option_packet(self.seat, 0, 0, [wire.card_id(card)])
        self.assertIs(self.match(21220, body, "pindian", self.p.hand), card)
        body = wire.option_packet(self.seat, 1, SPELL["fanjian"], [3])
        self.assertEqual(self.match(21220, body, "fanjian", tuple(wire.SUITS)), "spade")
        self.assertIs(self.match(21219, struct.pack("<BH", self.seat, 2),
                                 "pindian", self.p.hand), wire.INVALID)

    def test_display_partition_and_hidden_card(self):
        cards = self.p.hand
        ids = list(map(wire.card_id, cards))
        self.m.displayed[self.seat] = "guanxing", cards
        self.assertFalse(self.m.accept_display(self.seat, [*ids, ids[0], 0]))
        self.assertTrue(self.m.accept_display(self.seat, [*ids[1:], 0, ids[0]]))
        self.assertEqual(self.m.selections[self.seat, "deck_bottom"], cards[:1])
        body = wire.MOVE.pack(0, 0, 0, 0, 0, 0, self.seat, 0, 1, 1) + bytes(2)
        self.assertEqual(self.match(21209, body, "choose_card", ["hand"]), "hand")
        with self.assertRaises(struct.error):
            wire.decode(21209, body[:-1])


class TableClient:
    def __init__(self):
        self.packets = []
        self.on_send = None

    def send(self, mid, data):
        self.packets.append((mid, data))
        if self.on_send:
            self.on_send(mid, data)


class MatchInteractionTest(unittest.TestCase):
    def setUp(self):
        self.g = Game("05p", 7)
        for _ in range(5):
            self.g.add_ai()
        self.g.assign_roles()
        self.p, self.q, self.t = self.g.players[:3]
        self.client = TableClient()
        self.m = Match(self.g, {0: self.client}, 1)
        self.g.observer = self.m.event
        self.g.ask_empty = self.m.revealed = True
        self.g.select_discards = self.m.select_discards
        self.delays = []
        self.m.delay_seconds = self.delay
        for p in self.g.players:
            self.g.set_general(p, "caocao", full=True)
            p.skills.clear()
            p.controller = self.m.choose
        self.m.sync()

    def delay(self, low, high):
        self.delays.append((low, high))
        return 0

    def give(self, p, name):
        card = next(c for c in self.g.pile if c.name == name)
        self.g.pile.remove(card)
        p.hand.append(card)
        self.m.sync()
        return card

    def use_packet(self, seat, card, *targets):
        return struct.pack("<BHBB", seat, wire.card_id(card), len(targets), 0) + bytes(targets)

    def test_lightning_and_aoe_reply_targets(self):
        card = self.give(self.p, "lightning")
        self.client.on_send = lambda mid, data: self.m.submit(0, 21210, self.use_packet(0, card)) if mid == 21214 else None
        action = self.g.choose(self.p, "play", legal_actions(self.g, self.p), True)
        self.g.play_action(self.p, action)
        self.assertEqual(self.p.delayed, {"lightning": card})
        for cause, name in (("savage_assault", "slash"), ("archery_attack", "jink")):
            with self.subTest(cause=cause):
                self.m.cause, self.m.source = SPELL[cause], 2
                card = self.give(self.p, name)
                good_target = 2 if cause == "savage_assault" else 1
                def reply(mid, body):
                    if mid == 21215:
                        self.m.submit(0, 21210, self.use_packet(0, card, good_target))
                self.client.on_send = reply
                bad = wire.decode(21210, self.use_packet(0, card, 4))
                self.assertIs(wire.match_reply(21210, bad, "response", self.p, [Action(name, (card,))],
                                               True, self.m.seats, SPELL[cause], (1, 2)), wire.INVALID)
                result = self.g.respond(self.p, (name,), target=self.q)
                self.assertEqual(result.cards, (card,))
                self.assertIn(card, self.g.discard)
                self.assertIn((21210, self.use_packet(0, card, 1)), self.client.packets)

    def test_collateral_victim_responds_to_weapon_holder(self):
        self.g.nullification_window = self.m.nullification_window
        self.give(self.q, "fire_slash")
        jink = self.give(self.p, "jink")
        def answer(mid, data):
            if mid == 21215 and data[4] == 0:
                self.assertEqual(struct.unpack("<IBBBHHI", data)[1:], (0, 1, 1, SPELL["slash"], 7, 0))
                self.m.submit(0, 21210, self.use_packet(0, jink, 1))
        self.client.on_send = answer
        hp = self.p.hp
        self.g.play_action(self.t, Action("collateral", (self.give(self.t, "collateral"),), (self.q, self.p)))
        self.assertIn(jink, self.g.discard)
        self.assertEqual(hp, self.p.hp)

    def test_guhuo_declaration_questions_and_reveal(self):
        other = TableClient()
        self.m.clients[1] = other
        self.m.viewers = tuple(self.m.clients.items())
        for owner, challenger, challenge in ((self.q, self.p, True), (self.p, self.q, False)):
            seat, who = self.m.seats[owner], self.m.seats[challenger]
            self.g.set_general(owner, "yuji", full=True)
            cost = self.give(owner, "peach")
            req = wire.spell_packet(seat, SPELL["guhuo"], GENERAL["yuji"], [wire.card_id(cost)], [who],
                                    (SPELL["fire_slash"], 6))
            def answer(mid, data):
                if mid == 21214:
                    self.m.submit(seat, 21212, req)
                if mid == 21215 and data[4] == who:
                    _, _, target, source, spell, kind, _ = struct.unpack("<IBBBHHI", data)
                    if kind == 16:
                        self.assertEqual((target, source, spell), (who, seat, SPELL["guhuo"]))
                        self.m.submit(who, 21220, wire.option_packet(who, 2, spell, [int(challenge)]))
                    else:
                        self.m.submit(who, 21219, struct.pack("<BH", who, 2))
            observer = self.m.clients[who]
            self.m.clients[seat].on_send = None
            observer.on_send = answer
            observer.packets.clear()
            if challenge:
                self.m.trust.add(seat)
                def ai(g, p, prompt, opts, optional, ctx):
                    if prompt == "play":
                        return next(a for a in opts if a.skill == "guhuo" and a.name == "fire_slash"
                                    and a.cards == (cost,) and a.targets == (challenger,))
                self.m.ai = ai
            else:
                self.m.trust.clear()
                self.m.clients[seat].on_send = lambda mid, data: self.m.submit(seat, 21212, req) if mid == 21214 else None
            action = self.g.choose(owner, "play", legal_actions(self.g, owner), True)
            self.assertEqual((action.name, action.skill), ("fire_slash", "guhuo"))
            self.m.ai = lambda g, p, prompt, opts, optional, ctx: None
            self.g.play_action(owner, action)
            packets = observer.packets
            declared = next(wire.decode(mid, body) for mid, body in packets if mid == 21212)
            self.assertEqual((declared.cards, declared.params), ((), (SPELL["slash"], 6)))
            moves = [wire.MOVE.unpack_from(body) for mid, body in packets if mid == 21209]
            self.assertTrue(any(m[:2] == (HAND, STACK) and m[7:] == (SPELL["guhuo"], 1, 0) for m in moves))
            self.assertEqual(any(m[:2] == (STACK, STACK) for m in moves), challenge)
            mark = (21220, wire.option_packet(who, 2, SPELL["guhuo"], [int(challenge)]))
            result = (21220, wire.option_packet(seat, 4, SPELL["guhuo"],
                      [int(not challenge), wire.card_id(cost) if challenge else 0, SPELL["slash"], 6]))
            self.assertLess(packets.index(mark), packets.index(result))
            owner.skills.clear()

    def test_peach_removes_duplicate_buqu_and_stops_rescue_at_zero(self):
        self.g.set_general(self.p, "zhoutai", full=True)
        self.p.hp = 1
        peach = self.give(self.q, "peach")
        pair = [c for c in self.g.pile if c.rank == 5][:2]
        for c in pair:
            self.g.pile.remove(c)
        self.g.pile.extend(pair)
        prompts = []
        def answer(mid, data):
            if mid == 21217 and data[4] == 0:
                if struct.unpack("<IBBBHH", data)[-1] == SPELL["buqu"]:
                    self.m.submit(0, 21212, wire.spell_packet(0, SPELL["buqu"], GENERAL["zhoutai"]))
                else:
                    self.m.submit(0, 21219, struct.pack("<BH", 0, 2))
            if mid == 21215 and data[4] == 0:
                prompts.append(struct.unpack("<IBBBHHI", data)[-2])
                body = wire.MOVE.pack(REMOVED, DISCARD, 0, 0, 0, 0, 0, 0, 1, 1)
                self.m.submit(0, 21209, body + wire.words([wire.card_id(pair[0])]))
        self.client.on_send = answer
        self.m.ai = lambda g, p, prompt, opts, optional, ctx: next(iter(opts), None)
        self.g.lose_hp(self.p, 2)
        self.assertEqual(prompts, [15])
        self.assertTrue(self.p.alive)
        self.assertEqual(self.p.hp, 0)
        self.assertEqual(self.p.piles["buqu"], [pair[1]])
        self.assertIn(peach, self.g.discard)
        moves = [wire.MOVE.unpack_from(b) for mid, b in self.client.packets if mid == 21209]
        self.assertEqual([(m[0], m[1], m[6], m[9]) for m in moves if m[7] == SPELL["buqu"]],
                         [(1, REMOVED, 0, 2), (REMOVED, DISCARD, 0, 1)])

    def test_leiji_selection_announced_before_judgment(self):
        self.g.set_general(self.p, "zhangjiao", full=True)
        self.p.skills.discard("guidao")
        used = wire.spell_packet(0, SPELL["leiji"], GENERAL["zhangjiao"], targets=[2])
        def answer(mid, data):
            if mid == 21217:
                self.assertEqual(struct.unpack("<IBBBHH", data)[1:], (0, 255, 0, SPELL["jink"], SPELL["leiji"]))
                self.m.submit(0, 21212, used)
        self.client.on_send = answer
        self.g.emit("responded", self.p, action=Action("jink"))
        mark = self.client.packets.index((21212, used))
        self.assertEqual(wire.decode(*self.client.packets[mark + 1]).seat, 2)
        self.assertEqual(self.client.packets[mark + 1][0], 21220)

    def test_initial_huashen_opens_for_zuoci_and_accepts_skill(self):
        from chibi.generals.mountain import transform
        self.g.set_general(self.p, "zuoci", full=True)
        self.p.forms = ["daqiao"]
        def answer(mid, data):
            if mid == 21215:
                self.assertEqual(struct.unpack("<IBBBHHI", data)[1:], (0, 0, 0, SPELL["huashen"], 24, 0))
                self.m.submit(0, 21220, wire.option_packet(0, 0, SPELL["huashen"],
                              [GENERAL["daqiao"], SPELL["liuli"], wire.COUNTRY["wu"]]))
        self.client.on_send = answer
        transform(self.g, self.p, required=True)
        self.assertEqual(self.p.borrowed, "liuli")
        self.assertEqual(self.p.kingdom, "wu")

    def test_beige_human_cost_and_victim(self):
        self.g.set_general(self.p, "caiwenji", full=True)
        c = self.give(self.p, "peach")
        def answer(mid, data):
            if mid == 21217:
                self.assertEqual(struct.unpack("<IBBBHH", data)[1:], (0, 1, 2, SPELL["slash"], SPELL["beige"]))
                self.m.submit(0, 21212, wire.spell_packet(0, SPELL["beige"], GENERAL["caiwenji"],
                                                        [wire.card_id(c)]))
        self.client.on_send = answer
        self.g.play_action(self.t, Action("slash", (self.give(self.t, "slash"),), (self.q,)))
        self.assertIn(c, self.g.discard)
        self.assertIn((21212, wire.spell_packet(0, SPELL["beige"], GENERAL["caiwenji"],
                                                [wire.card_id(c)], [1])), self.client.packets)

    def test_quhu_victim_comes_from_option_reply(self):
        self.g.set_general(self.p, "xunyu", full=True)
        self.g.set_general(self.t, "yuji", full=True)
        victim = self.g.players[-1]
        high = next(c for c in self.g.pile if c.rank == 13)
        low = next(c for c in self.g.pile if c.rank == 1)
        # Seat one can reach both Yu Ji and the selected victim.
        weapon = self.give(self.q, "kylin_bow")
        self.g.play_action(self.q, Action(weapon.name, (weapon,)))
        for p, card in ((self.p, high), (self.q, low)):
            self.g.pile.remove(card)
            p.hand.append(card)
        def answer(mid, data):
            if mid == 21215 and data[4] == 0:
                kind = struct.unpack("<IBBBHHI", data)[5]
                values = [wire.card_id(high)] if kind == 20 else [4]
                self.m.submit(0, 21220, wire.option_packet(0, 0, 0, values))
        self.client.on_send = answer
        before = victim.hp, self.t.hp
        self.g.play_action(self.p, Action("@quhu", targets=(self.q,)))
        self.assertEqual((victim.hp, self.t.hp), (before[0] - 1, before[1]))

    def test_wuyan_shows_on_owner_in_both_directions(self):
        self.g.set_general(self.q, "xushu", full=True)
        for src, dst in ((self.q, self.t), (self.t, self.q)):
            hp = dst.hp
            self.client.packets.clear()
            self.g.play_action(src, Action("duel", (self.give(src, "duel"),), (dst,)))
            self.assertEqual(hp, dst.hp)
            self.assertIn((21212, wire.spell_packet(1, SPELL["wuyan"], GENERAL["xushu"])), self.client.packets)

    def test_tianxiang_one_prompt_for_spade_and_recipient(self):
        self.g.set_general(self.p, "xiaoqiao", full=True)
        c = next(c for c in self.g.pile if c.suit == "spade")
        self.g.pile.remove(c)
        self.p.hand.append(c)
        used = wire.spell_packet(0, SPELL["tianxiang"], GENERAL["xiaoqiao"], [wire.card_id(c)], [2])
        prompts = []
        def answer(mid, data):
            if mid == 21217:
                prompts.append(struct.unpack("<IBBBHH", data)[-1])
                self.m.submit(0, 21212, used)
        self.client.on_send = answer
        hp = self.p.hp, self.t.hp
        self.g.damage(self.q, self.p)
        self.assertEqual(prompts, [SPELL["tianxiang"]])
        self.assertEqual((self.p.hp, self.t.hp), (hp[0], hp[1] - 1))
        self.assertIn((21212, wire.spell_packet(0, SPELL["hongyan"], GENERAL["xiaoqiao"])), self.client.packets)
        mid, data = self.client.packets[self.client.packets.index((21212, used)) + 1]
        self.assertEqual((mid, *wire.MOVE.unpack_from(data)[:2]), (21209, HAND, DISCARD))

    def test_limited_skills_publish_game_count_and_cannot_repeat(self):
        self.g.set_general(self.q, "shenzhouyu", full=True)
        self.g.play_action(self.q, Action("@smallyeyan", targets=(self.t,)))
        self.assertFalse(any(a.name.endswith("yeyan") for a in legal_actions(self.g, self.q)))
        self.g.set_general(self.t, "pangtong", full=True)
        self.t.hp = 1
        self.g.lose_hp(self.t)
        self.assertEqual(self.t.hp, 3)
        from chibi.generals import fire
        self.t.hp = 0
        fire.event(self.g, "dying", self.t, {})
        self.assertEqual(self.t.hp, 0)
        for seat, skill in ((1, "smallyeyan"), (2, "niepan")):
            msg = struct.pack("<B?HBi", seat, True, SPELL[skill], 1, 1)
            self.assertEqual(self.client.packets.count((21252, msg)), 1)

    def test_chain_accepts_recast_self_and_reversed_pair(self):
        self.g.set_general(self.p, "pangtong", full=True)
        self.g.nullification_window = self.m.nullification_window
        for convert in (False, True):
            for targets in ((), (0,), (2, 1)):
                c = next(c for c in self.g.pile if
                         (c.suit == "club" and c.name != "iron_chain" if convert else c.name == "iron_chain"))
                self.g.pile.remove(c)
                self.p.hand.append(c)
                packet = ((21212, wire.spell_packet(0, SPELL["lianhuan"], GENERAL["pangtong"],
                                                    [wire.card_id(c)], targets)) if convert else
                          (21210, self.use_packet(0, c, *targets)))
                self.client.on_send = lambda mid, data: self.m.submit(0, *packet) if mid == 21214 else None
                a = self.g.choose(self.p, "play", legal_actions(self.g, self.p), True)
                self.assertEqual({self.m.seats[q] for q in a.targets}, set(targets))
                before = [q.chained for q in self.g.players]
                self.g.play_action(self.p, a)
                self.assertEqual([q.chained for q in self.g.players],
                                 [value ^ (seat in targets) for seat, value in enumerate(before)])

    def test_shensu_both_phases(self):
        self.g.set_general(self.p, "xiahouyuan", full=True)
        for phase in ("judge", "play"):
            self.p.phase = phase
            ids = [wire.card_id(self.give(self.p, "spear"))] if phase == "play" else []
            msg = wire.spell_packet(0, SPELL["shensu"], GENERAL["xiahouyuan"], ids, [1])
            self.client.on_send = lambda mid, data: self.m.submit(0, 21212, msg) if mid == 21217 else None
            hp = self.q.hp
            self.assertTrue(self.g.emit("phase", self.p, phase=phase)["cancel"])
            self.assertEqual(self.q.hp, hp - 1)
            self.assertIn((21212, msg), self.client.packets)

    def test_zaoxian_grants_jixi_and_accepts_field_card(self):
        self.g.set_general(self.p, "dengai", full=True)
        field = self.g.take_many(3)
        self.p.piles["fields"].extend(field)
        self.m.sync()
        self.g.emit("phase", self.p, phase="start")
        self.assertIn((21252, struct.pack("<B?HBi", 0, False, 1, 1, 139)), self.client.packets)
        stolen = self.give(self.q, "slash")
        self.g.nullification_window = self.m.nullification_window
        use = wire.spell_packet(0, 139, GENERAL["dengai"], [wire.card_id(field[1])], [1])
        def answer(mid, data):
            if mid == 21214:
                self.m.submit(0, 21212, use)
            elif mid == 21215:
                self.m.submit(0, 21209, wire.MOVE.pack(HAND, HAND, 1, 0, 0, 0, 0, 0, 1, 1) + wire.words([0]))
        self.client.on_send = answer
        a = self.g.choose(self.p, "play", legal_actions(self.g, self.p), True)
        self.g.play_action(self.p, a)
        self.assertIn(stolen, self.p.hand)
        self.assertIn(field[1], self.g.discard)

    def test_lijian_discards_selected_cost_with_activation(self):
        self.g.set_general(self.p, "diaochan", full=True)
        self.g.select_skill_cost = self.m.select_skill_cost
        self.give(self.p, "slash")
        cost = self.give(self.p, "peach")
        used = wire.spell_packet(0, SPELL["lijian"], GENERAL["diaochan"], [wire.card_id(cost)], [1, 2])
        self.client.on_send = lambda mid, data: self.m.submit(0, 21212, used) if mid == 21214 else None
        action = self.g.choose(self.p, "play", legal_actions(self.g, self.p), True)
        self.g.play_action(self.p, action)
        mid, body = self.client.packets[self.client.packets.index((21212, used)) + 1]
        self.assertEqual((mid, *wire.MOVE.unpack_from(body)[:2]), (21209, HAND, DISCARD))
        self.assertEqual(wire.decode(mid, body).cards, (wire.card_id(cost),))

    def test_counters_share_timers_and_only_one_wins_each_window(self):
        other = TableClient()
        self.m.clients[1] = other
        self.m.viewers = tuple(self.m.clients.items())
        first = self.give(self.p, "nullification")
        second = self.give(self.q, "nullification")
        windows = []
        def reply(mid, data):
            if mid == 21217:
                _, seat, target, source, cause, _ = struct.unpack("<IBBBHH", data)
                windows.append((seat, target, source, cause))
                if cause == SPELL["duel"]:
                    self.m.submit(0, 21210, self.use_packet(0, first, 2))
                self.assertIn(second, self.q.hand)
                self.m.submit(1, 21210, self.use_packet(1, second, 2))
        other.on_send = reply
        self.client.packets.clear()
        self.g.nullification_window = self.m.nullification_window
        self.assertFalse(tricks.cancelled(self.g, self.p, self.t, Action("duel")))
        self.assertEqual(windows, [(250, 2, 0, SPELL["duel"]), (250, 2, 0, SPELL["nullification"])])
        self.assertEqual(sum(mid == 21217 for mid, _ in self.client.packets), 1)
        for client in (self.client, other):
            self.assertFalse(any(mid == 21215 for mid, _ in client.packets))
            timers = [data[0] for mid, data in client.packets if mid == 21259]
            self.assertEqual(timers, list(range(5)) * 2)
            self.assertGreaterEqual(sum(mid == 21265 for mid, _ in client.packets), 2)
        self.assertEqual(self.g.discard, [first, second])

    def test_delayed_judgment_matches_game_effect(self):
        for trick, suit, rank, effective in (
                ("indulgence", "heart", 1, False), ("indulgence", "diamond", 1, True),
                ("supply_shortage", "club", 2, False), ("supply_shortage", "heart", 2, True),
                ("lightning", "spade", 1, False), ("lightning", "spade", 2, True),
                ("lightning", "spade", 9, True), ("lightning", "spade", 10, False)):
            with self.subTest(trick=trick, suit=suit, rank=rank):
                self.p.hp = 5
                self.p.turn.clear()
                delayed = self.give(self.p, trick)
                self.p.hand.remove(delayed)
                self.p.delayed[trick] = delayed
                card = next(c for c in self.g.pile if (c.suit, c.rank) == (suit, rank))
                self.g.pile.remove(card)
                self.g.pile.append(card)
                self.client.packets.clear()
                self.g.nullification_window = lambda *args: None
                tricks.judgments(self.g, self.p)
                self.assertIn((21220, wire.option_packet(0, 7, SPELL[trick],
                                                         [int(effective), wire.card_id(card)])), self.client.packets)
                self.assertEqual(bool(self.p.turn.get("skip")) or self.p.hp < 5, effective)
                # Reuse the physical deck for the next independent case.
                for p in self.g.players:
                    self.g.pile.extend(p.delayed.values())
                    p.delayed.clear()
                self.g.pile.extend(self.g.discard)
                self.g.discard.clear()

    def test_zhiheng_one_selection_and_grouped_moves(self):
        cards = [self.give(self.p, name) for name in ("slash", "jink", "peach")]
        self.p.skills.add("zhiheng")
        self.g.select_skill_cost = self.m.select_skill_cost
        self.client.packets.clear()
        ids = [wire.card_id(c) for c in cards[:2]]
        def select(mid, data):
            if mid == 21214:
                self.m.submit(0, 21212, wire.spell_packet(0, SPELL["zhiheng"], GENERAL[self.p.general], ids))
        self.client.on_send = select
        action = self.g.choose(self.p, "play", legal_actions(self.g, self.p), True)
        self.g.play_action(self.p, action)
        events = [(mid, body) for mid, body in self.client.packets if mid in (21212, 21209, 21215, 21214)]
        self.assertEqual([mid for mid, _ in events], [21214, 21212, 21209, 21209])
        self.assertEqual(wire.decode(*events[1]).cards, tuple(ids))
        moves = [wire.MOVE.unpack_from(body) for _, body in events[2:]]
        self.assertEqual([(m[0], m[1], m[7], m[8]) for m in moves],
                         [(HAND, DISCARD, SPELL["zhiheng"], 2), (1, HAND, SPELL["zhiheng"], 2)])
        self.assertEqual(len(self.p.hand), 3)
        self.assertIn(cards[2], self.p.hand)

    def test_paoxiao_starts_at_second_slash(self):
        self.p.skills.add("paoxiao")
        self.p.phase = "play"
        for count, name in enumerate(("slash", "thunder_slash", "fire_slash")):
            card = self.give(self.p, name)
            self.g.play_action(self.p, Action(name, (card,), (self.q,)))
            skills = [wire.decode(mid, body).spell for mid, body in self.client.packets if mid == 21212]
            self.assertEqual(skills.count(SPELL["paoxiao"]), count)

    def test_empty_play_survives_timeout_until_discard(self):
        prompts = []
        def reply(mid, data):
            if mid == 21214:
                prompts.append(data)
                self.assertLessEqual(len(prompts), 4)
                kind = 1 if len(prompts) == 4 else 2
                self.m.submit(0, 21219, struct.pack("<BH", 0, kind))
        self.client.on_send = reply
        self.assertIsNone(self.g.choose(self.p, "play", (), True))
        self.assertEqual(len(prompts), 4)

    def test_counter_window_considers_guhuo_and_kanpo(self):
        self.client.packets.clear()
        self.assertIsNone(self.m.ask_nullification(self.q, self.t, "duel", "nullification_bad"))
        self.assertFalse(self.client.packets)
        self.assertFalse(self.delays)
        self.give(self.p, "lightning")
        for skill in ("guhuo", "kanpo"):
            self.p.skills = {skill}
            self.client.packets.clear()
            self.client.on_send = lambda mid, data: self.m.submit(0, 21219, struct.pack("<BH", 0, 2)) if mid == 21217 else None
            self.assertIsNone(self.m.ask_nullification(self.q, self.t, "duel", "nullification_bad"))
            self.assertIn(21217, [mid for mid, _ in self.client.packets])

    def test_guicai_reveals_replacement_before_result(self):
        self.p.skills.add("guicai")
        card = self.give(self.p, "peach")
        def reply(mid, data):
            if mid == 21217:
                self.assertEqual(struct.unpack("<IBBBHH", data)[2:], (1, self.m.source, SPELL["lightning"], SPELL["guicai"]))
                self.m.submit(0, 21212, wire.spell_packet(0, SPELL["guicai"], GENERAL[self.p.general],
                                                         [wire.card_id(card)], [1]))
        self.client.on_send = reply
        self.client.packets.clear()
        self.assertIs(self.g.judge(self.q, "lightning", lambda c: c.suit != "spade", harmful=True), card)
        effects = [wire.decode(mid, data) for mid, data in self.client.packets if mid in (21212, 21220)]
        self.assertEqual([e.spell for e in effects], [SPELL["lightning"], SPELL["guicai"], SPELL["lightning"], SPELL["lightning"]])
        self.assertEqual(effects[1].cards, (wire.card_id(card),))
        self.assertEqual(effects[-1].params, (0, wire.card_id(card)))
        self.assertEqual(self.delays, [(0.5, 0.5), (0.5, 0.5), (1, 1)])

    def test_guose_move_and_judgment_use_distinct_spells(self):
        self.g.set_general(self.p, "daqiao", full=True)
        card = next(c for c in self.g.pile if c.suit == "diamond" and c.name == "jink")
        self.g.pile.remove(card)
        self.p.hand.append(card)
        action = next(a for a in legal_actions(self.g, self.p)
                      if a.skill == "guose" and a.cards == (card,) and a.targets == (self.q,))
        self.g.play_action(self.p, action)
        moves = [wire.MOVE.unpack_from(data) for mid, data in self.client.packets if mid == 21209]
        self.assertEqual([(m[3], m[6], m[7]) for m in moves if m[1] == JUDGE], [(1, 0, SPELL["guose"])])
        self.assertEqual(self.q.delayed, {"indulgence": card})
        judge = next(c for c in self.g.pile if c.suit == "spade")
        self.g.pile.remove(judge)
        self.g.pile.append(judge)
        self.g.nullification_window = lambda *args: None
        tricks.judgments(self.g, self.q)
        self.assertIn((21220, wire.option_packet(1, 7, SPELL["indulgence"], [1, wire.card_id(judge)])),
                      self.client.packets)
        self.assertIn("play", self.q.turn["skip"])

    def test_liuli_prompt_cost_and_redirect(self):
        self.g.set_general(self.p, "daqiao", full=True)
        cost = self.give(self.p, "peach")
        target = self.g.players[-1]
        effect = wire.spell_packet(0, SPELL["liuli"], GENERAL["daqiao"], [wire.card_id(cost)], [4])
        def reply(mid, data):
            if mid == 21217:
                self.assertEqual(struct.unpack("<IBBBHH", data)[1:], (0, 0, 1, SPELL["slash"], SPELL["liuli"]))
                self.m.submit(0, 21212, effect)
        self.client.on_send = reply
        hp = self.p.hp, target.hp
        self.g.play_action(self.q, Action("slash", (self.give(self.q, "slash"),), (self.p,)))
        self.assertEqual(self.client.packets.count((21212, effect)), 1)
        self.assertEqual(self.g.discard.count(cost), 1)
        self.assertEqual((self.p.hp, target.hp), (hp[0], hp[1] - 1))

    def test_ganglie_discard_and_cancel(self):
        self.g.set_general(self.q, "xiahoudun", full=True)
        for discard in (True, False):
            hp = self.p.hp
            paid = [self.give(self.p, n) for n in ("jink", "slash")]
            judge = next(c for c in self.g.pile if c.suit == "club")
            self.g.pile.remove(judge)
            self.g.pile.append(judge)
            self.client.packets.clear()
            def reply(mid, data):
                if mid == 21215:
                    self.assertEqual(struct.unpack("<IBBBHHI", data)[1:], (0, 0, 1, SPELL["ganglie"], 12, 0))
                    if discard:
                        ids = [wire.card_id(c) for c in reversed(paid)]
                        body = wire.MOVE.pack(HAND, DISCARD, 0, 0, 0, 0, 0, 0, 2, 2) + wire.words(ids)
                        self.m.submit(0, 21209, body)
                    else:
                        self.m.submit(0, 21219, struct.pack("<BH", 0, 2))
            self.client.on_send = reply
            self.g.damage(self.p, self.q)
            effects = [wire.decode(mid, data) for mid, data in self.client.packets if mid == 21212]
            self.assertEqual([(e.seat, e.spell, e.targets) for e in effects], [(1, SPELL["ganglie"], (0,))])
            self.assertEqual(self.p.hp, hp if discard else hp - 1)
            self.assertTrue(all(c in (self.g.discard if discard else self.p.hand) for c in paid))

    def test_crossbow_effect_uses_equipment_id_from_second_slash(self):
        weapon = self.give(self.p, "crossbow")
        self.g.play_action(self.p, Action(weapon.name, (weapon,)))
        self.p.phase = "play"
        effect = (21212, wire.spell_packet(0, SPELL["crossbow"], wire.card_id(weapon), owner=255))
        for count, name in enumerate(("slash", "fire_slash", "thunder_slash")):
            card = self.give(self.p, name)
            action = next(a for a in legal_actions(self.g, self.p) if a.cards == (card,) and a.targets == (self.q,))
            self.g.play_action(self.p, action)
            self.assertEqual(self.client.packets.count(effect), count)

    def test_aoe_after_previous_target_uses_yiji(self):
        attacker, guojia = self.g.players[-2:]
        self.g.set_general(guojia, "guojia", full=True)
        guojia.skills = {"yiji"}
        self.g.nullification_window = self.m.nullification_window
        def choose(g, p, prompt, opts, optional, ctx):
            return True if prompt == "yiji" else None
        guojia.controller = choose
        for trick, response, kind in (("savage_assault", "slash", 8), ("archery_attack", "jink", 7)):
            card = self.give(self.p, response)
            hp = self.p.hp
            prompts = []
            def reply(mid, data):
                if mid == 21215 and data[4] == 0:
                    prompts.append(struct.unpack("<IBBBHHI", data)[1:])
                    self.m.submit(0, 21210, self.use_packet(0, card, 3))
                elif mid == 21217 and data[4] == 250:
                    self.m.submit(0, 21219, struct.pack("<BH", 0, 2))
            self.client.on_send = reply
            self.g.play_action(attacker, Action(trick, (self.give(attacker, trick),)))
            self.assertEqual(prompts, [(0, 3, 3, SPELL[trick], kind, 0)])
            self.assertEqual(self.p.hp, hp)
            self.assertIn(card, self.g.discard)
            self.assertEqual(self.m.displayed[4][0], "yiji")

    def test_spear_and_axe_accept_reversed_cost_once(self):
        for weapon in ("spear", "axe"):
            equipment = self.give(self.p, weapon)
            self.p.hand.remove(equipment)
            self.p.equip["weapon"] = equipment
            cards = [self.give(self.p, name) for name in ("peach", "jink")]
            ids = [wire.card_id(c) for c in reversed(cards)]
            def reply(mid, data):
                if (weapon == "spear" and mid == 21214) or (weapon == "axe" and mid == 21217):
                    self.m.submit(0, 21212, wire.spell_packet(0, SPELL[weapon], wire.card_id(equipment), ids,
                                                            (1,) if weapon == "spear" else (), owner=255))
            self.client.on_send = reply
            if weapon == "spear":
                action = self.g.choose(self.p, "play", legal_actions(self.g, self.p), True)
            else:
                self.give(self.q, "jink")
                action = Action("slash", (self.give(self.p, "slash"),), (self.q,))
            self.client.packets.clear()
            hp = self.q.hp
            self.g.play_action(self.p, action)
            self.assertEqual(self.q.hp, hp - 1)
            self.assertTrue(all(self.g.discard.count(c) == 1 for c in cards))
            emitted = [wire.decode(mid, data) for mid, data in self.client.packets if mid == 21212]
            self.assertEqual([sorted(e.cards) for e in emitted if e.spell == SPELL[weapon]], [sorted(ids)])

    def test_ai_healing_cost_and_jizhi_timing(self):
        self.g.select_skill_cost = self.m.select_skill_cost
        for skill, count in (("qingnang", 1), ("jieyin", 2)):
            paid = [self.give(self.q, "slash") for _ in range(count)]
            self.t.hp = 1
            self.client.packets.clear()
            self.g.play_action(self.q, Action("@" + skill, targets=(self.t,)))
            messages = [(mid, data) for mid, data in self.client.packets if mid in (21212, 21209, 21214)]
            self.assertEqual([mid for mid, _ in messages], [21212, 21209])
            self.assertEqual(wire.decode(*messages[0]).cards, tuple(map(wire.card_id, paid)))
            self.assertEqual(self.t.hp, 2)
        self.q.skills.add("jizhi")
        self.g.emit("used", self.q, action=Action("duel"))
        self.assertEqual(len(self.q.hand), 1)
        self.assertEqual(self.delays, [])

    def test_wushuang_uses_skill_packet_for_slash_and_duel(self):
        self.p.skills.add("wushuang")
        self.g.nullification_window = self.m.nullification_window
        for name in ("slash", "duel"):
            card = self.give(self.p, name)
            self.client.packets.clear()
            self.g.play_action(self.p, Action(name, (card,), (self.q,)))
            self.assertEqual([wire.decode(mid, data).spell for mid, data in self.client.packets if mid == 21212],
                             [SPELL["wushuang"]])

    def test_empty_aoe_cancel_and_rescue_order(self):
        self.m.source, self.m.cause = 1, SPELL["archery_attack"]
        self.p.hp = 1
        # Leave the lord alive so the room can continue after the rescue.
        self.give(self.q, "peach")
        prompts = []
        rescues = []
        def reply(mid, data):
            if mid == 21215 and data[4] == 0:
                _, seat, _, _, spell, kind, _ = struct.unpack("<IBBBHHI", data)
                self.assertEqual((kind, spell, self.p.hp), (7, SPELL["archery_attack"], 1))
                prompts.append(kind)
                self.assertLessEqual(len(prompts), 2)
                if len(prompts) == 1:
                    self.m.submit(seat, 21220, wire.option_packet(seat, 16, SPELL["nullification"], [0]))
                else:
                    self.m.submit(seat, 21219, struct.pack("<BH", seat, 2))
            elif mid == 21217:
                _, seat, target, _, _, spell = struct.unpack("<IBBBHH", data)
                self.assertEqual((target, spell), (0, SPELL["peach"]))
                rescues.append(seat)
                if seat == 0:
                    self.assertEqual(self.p.hp, 0)
                    self.m.submit(seat, 21219, struct.pack("<BH", seat, 2))
        self.client.on_send = reply
        self.g.current = self.t
        self.m.ai = lambda g, p, prompt, opts, optional, ctx: next(iter(opts), None)
        if not self.g.respond(self.p, ("jink",), target=self.q):
            self.g.damage(self.q, self.p)
        self.assertEqual(len(prompts), 2)
        self.assertEqual(rescues, [2, 3, 4, 0, 1])
        self.assertEqual(self.delays.count((1, 3)), 3)
        self.assertEqual(self.p.hp, 1)

    def test_tuxi_broadcast_then_two_private_transfers(self):
        self.p.skills.add("tuxi")
        first = self.give(self.q, "slash")
        second = self.give(self.t, "jink")
        observer = TableClient()
        self.m.viewers += ((3, observer),)
        self.client.packets.clear()
        def reply(mid, data):
            if mid == 21217:
                self.m.submit(0, 21212, wire.spell_packet(0, SPELL["tuxi"], GENERAL["caocao"], targets=(2, 1)))
        self.client.on_send = reply
        self.assertTrue(self.g.emit("phase", self.p, phase="draw")["cancel"])
        for client, visible in ((self.client, 1), (observer, 0)):
            skill, *moves = [(mid, data) for mid, data in client.packets if mid in (21209, 21212)]
            self.assertEqual(wire.decode(*skill).targets, (2, 1))
            self.assertEqual(len(moves), 2)
            for (mid, data), owner in zip(moves, (2, 1)):
                self.assertEqual(mid, 21209)
                fields = wire.MOVE.unpack_from(data)
                self.assertEqual(fields[:4], (HAND, HAND, owner, 0))
                self.assertEqual(fields[6:], (0, SPELL["tuxi"], 1, visible))
        self.assertEqual(self.p.hand, [second, first])

    def test_ai_discard_batch_and_empty_phase_timing(self):
        self.q.hp = 1
        for name in ("slash", "jink", "peach"):
            self.give(self.q, name)
        self.client.packets.clear()
        self.q.phase = "discard"
        cards = self.g.phase_discard(self.q, len(self.q.hand) - self.g.hand_limit(self.q))
        moves = [wire.MOVE.unpack_from(data) for mid, data in self.client.packets if mid == 21209]
        self.assertEqual([(m[0], m[1], m[-2]) for m in moves], [(HAND, DISCARD, 2)])
        self.assertEqual(self.g.discard, cards)
        self.assertEqual(len(self.q.hand), 1)
        self.delays.clear()
        self.assertIsNone(self.g.choose(self.t, "play", (), True))
        for phase in ("discard", "finish"):
            self.g.emit("phase", self.t, phase=phase)
        self.assertEqual(self.delays, [(2, 4), (0.5, 0.5), (0.5, 0.5)])
