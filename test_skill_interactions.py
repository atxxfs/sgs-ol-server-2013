"""Drive the real Match inbox with replies from the Flash skill windows."""
import struct
import unittest
from collections import deque

from chibi import game_protocol as wire
from chibi.actions import legal_actions
from chibi.engine import Game
from chibi.game_protocol import card_id
from chibi.match import DISCARD, EQUIP, HAND, PILE, REMOVED, SPECIAL, Match
from chibi.model import Action
from chibi.wire_ids import SPELL
from test_game_protocol import TableClient


def ids(cards):
    return tuple(map(card_id, cards))


def use(skill, cards=(), targets=(), seat=0):
    return 21212, wire.spell_packet(seat, SPELL[skill], 0, ids(cards), targets)


def option(skill, values, kind=0, seat=0):
    return 21220, wire.option_packet(seat, kind, SPELL.get(skill, 0), values)


def move(values, owner=0, receiver=0, seat=0):
    n = len(values)
    return 21209, wire.MOVE.pack(0, 0, owner, receiver, 0, 0, seat, 0, n, n) + wire.words(values)


class SkillInteractionTest(unittest.TestCase):
    def setUp(self):
        self.g = g = Game("05p", 7)
        for _ in range(g.capacity):
            g.add_ai()
        g.assign_roles()
        self.p, self.q, self.t = g.players[:3]
        g.current = self.p
        self.clients = {i: TableClient() for i in range(3)}
        self.m = m = Match(g, self.clients, 1)
        m.delay_seconds = lambda *_: 0
        g.observer = m.event
        g.ask_empty = m.revealed = True
        g.select_discards = m.select_discards
        g.select_skill_cost = m.select_skill_cost
        for p in g.players:
            g.set_general(p, "caocao", full=True)
            p.skills.clear()
            p.controller = m.choose
        self.steps = deque()
        self.clients[0].on_send = self.answer
        m.sync()

    def tearDown(self):
        self.assertFalse(self.steps, "an expected skill prompt was never sent")
        self.assertFalse(self.m.pending)

    def give(self, p, name=None, suit=None, dest=None):
        c = next(c for c in self.g.pile if (name is None or c.name == name) and (suit is None or c.suit == suit))
        self.g.pile.remove(c)
        (p.hand if dest is None else dest).append(c)
        return c

    def expect(self, mid, skill, kind, *replies, seat=0):
        self.steps.append(((seat, mid, SPELL.get(skill, 0), kind), replies))

    def answer(self, mid, body):
        if mid not in (21214, 21215, 21217):
            return
        seat = body[4]
        if mid == 21214:
            skill, kind = 0, body[5]
        elif mid == 21217:
            skill, kind = struct.unpack_from("<H", body, 9)[0], None
        else:
            skill, kind = struct.unpack_from("<HH", body, 7)
        self.assertTrue(self.steps, (seat, mid, skill, kind))
        prompt, replies = self.steps.popleft()
        self.assertEqual((seat, mid, skill, kind), prompt)
        for msg, data in replies:
            self.m.submit(seat, msg, data)

    def moves(self, src, dst, skill, seat=0):
        for mid, data in self.clients[seat].packets:
            if mid == 21209:
                head = wire.MOVE.unpack_from(data)
                if head[:2] == (src, dst) and head[7] == SPELL[skill]:
                    yield head, data[wire.MOVE.size:]

    def play(self):
        action = self.g.choose(self.p, "play", legal_actions(self.g, self.p), True)
        self.assertIsNotNone(action)
        self.g.play_action(self.p, action)

    def test_haoshi_combines_target_and_half_of_hand(self):
        p = self.p
        self.g.draw(p, 6)
        self.g.draw(self.t, 1)
        p.turn["haoshi"] = True
        chosen = p.hand[::2]
        self.expect(21215, "haoshi", 3, option(None, [2, *ids(chosen)]),
                    option(None, [1, *ids(chosen[:1] * 3)]), option(None, [1, *ids(chosen)]))
        self.g.emit("after_draw", p)
        self.assertEqual(self.q.hand, chosen)
        for seat in (0, 1, 2):
            moves = list(self.moves(HAND, HAND, "haoshi", seat))
            self.assertEqual(b"".join(body for _, body in moves), wire.words(ids(chosen)) if seat != 2 else b"")

    def test_fangquan_cost_and_extra_turn(self):
        p = self.p
        p.skills.add("fangquan")
        card = self.give(p)
        self.expect(21217, "fangquan", None, use("fangquan"))
        self.assertTrue(self.g.emit("phase", p, phase="play")["cancel"])
        self.expect(21215, "fangquan", 24, option("fangquan", [card_id(card), 1]))
        self.g.emit("turn_end", p)
        self.assertIn(card, self.g.discard)
        self.assertEqual(list(self.g.extra), [self.q])
        self.assertIn(option("fangquan", [1], 16), self.clients[1].packets)

    def test_qiaobian_two_hands_and_direct_equipment_transfer(self):
        p = self.p
        p.skills.add("qiaobian")
        first, second = self.give(p), self.give(p)
        a, b = self.give(self.q), self.give(self.t)
        self.expect(21217, "qiaobian", None, use("qiaobian", [first]))
        self.expect(21215, "qiaobian", 19, option("qiaobian", [2, 1]))
        self.assertTrue(self.g.emit("phase", p, phase="draw")["cancel"])
        self.assertEqual(p.hand, [second, b, a])
        self.q.equip["armor"] = self.give(self.q, "vine", dest=[])
        armor = self.q.equip["armor"]
        self.expect(21217, "qiaobian", None, use("qiaobian", [second]))
        self.expect(21215, "qiaobian", 24, move(ids([armor]), 1, 2))
        self.assertTrue(self.g.emit("phase", p, phase="play")["cancel"])
        self.assertEqual(self.t.equip["armor"], armor)
        [(head, data)] = self.moves(EQUIP, EQUIP, "qiaobian")
        self.assertEqual((head[2:4], data), ((1, 2), wire.words(ids([armor]))))

    def test_guzheng_two_lists_return_and_optional_obtain(self):
        self.p.skills.add("guzheng")
        for take in (0, 1):
            cards = [self.give(self.q), self.give(self.q)]
            self.g.discard_batch(self.q, cards)
            self.expect(21217, "guzheng", None, use("guzheng"))
            self.expect(21215, "guzheng", 24, option("guzheng", [card_id(cards[1]), take]))
            self.g.emit("discarded", self.q, cards=cards)
            self.assertIn(cards[1], self.q.hand)
            self.assertIn(cards[0], self.p.hand if take else self.g.discard)
        self.assertEqual(len(list(self.moves(DISCARD, DISCARD, "guzheng"))), 4)
        self.assertFalse(list(self.moves(DISCARD, DISCARD, "guzheng", 1)))

    def test_yongsi_guzheng_nested_discard_only_returns_owners_card(self):
        # YongSi loses an equipment, causing XuanFeng to discard a third seat's
        # card. GuZheng shows both but can only return the first one.
        p = self.p
        p.skills.update(("yongsi", "xuanfeng"))
        p.turn["skip"] = {"start", "judge", "draw", "play", "finish"}
        self.q.skills.add("guzheng")
        armor = self.give(p, "vine", dest=[])
        p.equip["armor"] = armor
        other = self.give(self.t)
        self.expect(21215, "yongsi", 2, move(ids([armor])))
        self.expect(21217, "xuanfeng", None, use("xuanfeng", targets=[2]))
        self.expect(21215, "xuanfeng", 2, move([0], 2))
        self.expect(21217, "guzheng", None, use("guzheng", seat=1), seat=1)
        self.expect(21215, "guzheng", 24, option("guzheng", [card_id(other), 0], seat=1),
                    option("guzheng", [card_id(armor), 1], seat=1), seat=1)
        self.g.take_turn(p)
        offered = [body for _, body in self.moves(DISCARD, DISCARD, "guzheng", 1)]
        self.assertEqual(offered, [wire.words(ids([armor, other])), wire.words(ids([armor]))])
        self.assertEqual((p.hand, self.q.hand), ([armor], [other]))
        self.assertIsNone(self.g.phase_discards)

    def test_huangtian_hidden_payment_and_lord_button_resets(self):
        self.p.kingdom = "qun"
        self.q.skills.add("huangtian")
        gift = self.give(self.p, "jink")
        self.expect(21214, None, 1, use("huangtian", [gift], [1]))
        self.play()
        observer = self.clients[2].packets
        [skill] = [wire.decode(mid, data) for mid, data in observer if mid == 21212]
        self.assertEqual((skill.spell, skill.cards, skill.targets), (SPELL["huangtian"], (), (1,)))
        self.assertEqual([b for _, b in self.moves(HAND, HAND, "huangtian", 2)], [b""])
        self.assertEqual(self.q.hand, [gift])
        self.assertIn((21252, struct.pack("<B?HBi", 1, True, SPELL["huangtian"], 1, 1)), observer)
        self.p.used.clear()
        self.m.sync()
        self.assertIn((21252, struct.pack("<B?HBi", 1, True, SPELL["huangtian"], 1, 0)), observer)

    def test_zhiba_refusal_then_pindian_backs_and_obtain(self):
        self.p.kingdom = "wu"
        self.q.skills.add("suncezhiba")
        self.q.marks["hunzi"] = 1
        a, b = sorted(self.g.pile[:2], key=lambda c: c.rank)
        self.g.pile.remove(a)
        self.g.pile.remove(b)
        self.p.hand.append(a)
        self.q.hand.append(b)
        self.expect(21214, None, 1, use("zhiba", targets=[1]))
        self.expect(21215, "zhiba", 24, option("zhiba", [0], 16, 1), seat=1)
        self.play()
        self.assertIn(option("zhiba", [0], 17, 1), self.clients[2].packets)
        self.assertEqual(self.p.hand, [a])
        self.p.used.clear()
        self.expect(21214, None, 1, use("zhiba", targets=[1]))
        self.expect(21215, "zhiba", 24, option("zhiba", [1], 16, 1), seat=1)
        self.expect(21215, "zhiba", 20, option(None, ids([a])))
        self.expect(21215, "zhiba", 20, option(None, ids([b]), seat=1), seat=1)
        self.expect(21215, "zhiba", 25, option("zhiba", [1], 16, 1), seat=1)
        self.play()
        self.assertEqual(self.q.hand, [a, b])
        packets = self.clients[1].packets
        back = option("zhiba", [0], 11)
        second_prompt = next((mid, data) for mid, data in packets
                             if mid == 21215 and data[4] == 1 and struct.unpack_from("<H", data, 9)[0] == 20)
        self.assertLess(packets.index(back), packets.index(second_prompt))
        self.assertNotIn(option("zhiba", ids([a]), 11), packets)
        self.assertIn(option("zhiba", [1, 0, *ids([a, b])], 9), packets)

    def test_luoying_partial_batch_has_one_dialog(self):
        self.p.skills.add("luoying")
        a, b, c = [self.give(self.q, suit=s) for s in ("club", "heart", "club")]
        self.expect(21217, "luoying", None, use("luoying"))
        self.expect(21215, "luoying", 24, move(ids([b])), move(ids([c])))
        self.g.discard_batch(self.q, [a, b, c])
        self.assertEqual(self.p.hand, [c])
        self.assertEqual(self.g.discard, [a, b])
        self.assertFalse(self.m.selections)

    def test_xuanfeng_two_players_and_hidden_cards(self):
        self.p.skills.add("xuanfeng")
        self.p.turn["discarded_hand_count"] = 2
        cards = [self.give(self.q), self.give(self.t)]
        self.expect(21217, "xuanfeng", None, use("xuanfeng", targets=[1]))
        self.expect(21215, "xuanfeng", 2, move([0], 1))
        self.expect(21215, "xuanfeng", 19, option("xuanfeng", [2]))
        self.expect(21215, "xuanfeng", 2, move([0], 2))
        self.g.emit("discarded", self.p, cards=[])
        self.assertEqual(self.g.discard, cards)

    def test_yinghun_select_mode_and_batch_discard(self):
        self.p.skills.add("yinghun")
        self.p.hp -= 2
        cards = [self.give(self.q), self.give(self.q)]
        self.expect(21217, "yinghun", None, use("yinghun", targets=[1]))
        self.expect(21215, "yinghun", 24, option("yinghun", [0], 16))
        self.expect(21215, "yinghun", 2, move(ids(cards), 1, seat=1), seat=1)
        self.g.emit("phase", self.p, phase="start")
        self.assertEqual(len(self.q.hand), 1)
        self.assertEqual(self.g.discard, cards)

    def test_qinyin_second_window_and_result(self):
        self.p.skills.add("qinyin")
        self.t.hp -= 1
        self.expect(21217, "qinyin", None, use("qinyin"))
        self.expect(21215, "qinyin", 24, option("qinyin", [1], 16))
        self.g.emit("discarded", self.p, cards=self.g.pile[:2])
        self.assertEqual(self.t.hp, self.t.max_hp)
        self.assertIn(option("qinyin", [1], 16), self.clients[2].packets)

    def test_xuanhuo_transfer_actual_card_to_third_seat(self):
        self.p.skills.add("xuanhuo")
        gift = self.give(self.p, suit="heart")
        self.expect(21214, None, 1, use("xuanhuo", [gift], [1]))
        self.expect(21215, "xuanhuo", 2, move([0], 1))
        self.expect(21215, "xuanhuo", 19, move([0], 0, 2), move(ids([gift]), 0, 2))
        self.play()
        self.assertEqual(self.t.hand, [gift])

    def test_multiple_peaches_are_checked_and_consumed_in_order(self):
        cards = [self.give(self.p, "peach") for _ in range(2)]
        self.q.hp = -1
        header = bytes((0, 2, 0))
        self.expect(21217, "peach", None, (21211, header + wire.words(ids(cards[:1] * 2))),
                    (21211, header + wire.words(ids(cards[::-1]))))
        self.g.check_hp(self.q, self.t)
        self.assertEqual(self.q.hp, 1)
        self.assertEqual(self.g.discard, cards[::-1])
        self.assertFalse(self.m.rescue_cards)

    def test_guanxing_private_order_preview_and_result(self):
        self.p.skills.add("guanxing")
        cards = self.g.pile[-5:]
        preview = option(None, [0, 2, 1], 12)
        invalid = option(None, [6, 2, 1], 12)
        self.expect(21217, "guanxing", None, use("guanxing"))
        self.expect(21215, "guanxing", 6, invalid, preview, move([*ids(cards[:2]), 0, *ids(cards[2:])]))
        self.g.emit("phase", self.p, phase="start")
        self.assertEqual(self.g.pile[-2:], cards[:2][::-1])
        self.assertEqual(self.g.pile[:3], cards[2:][::-1])
        self.assertNotIn(preview, self.clients[0].packets)
        self.assertIn(preview, self.clients[1].packets)
        self.assertNotIn(invalid, self.clients[1].packets)
        self.assertIn(option("guanxing", [2, 3], 6), self.clients[2].packets)
        self.assertEqual([data for _, data in self.moves(PILE, SPECIAL, "guanxing", 1)], [b""])

    def test_shelie_one_card_per_suit(self):
        self.p.skills.add("shelie")
        cards = self.g.pile[-5:]
        picked = list({c.suit: c for c in cards}.values())
        self.expect(21217, "shelie", None, use("shelie"))
        self.expect(21215, "shelie", 24, move(ids(cards)), move(ids(picked)))
        self.g.emit("phase", self.p, phase="draw")
        self.assertCountEqual(self.p.hand, picked)
        self.assertCountEqual(self.g.discard, set(cards) - set(picked))

    def test_xinzhan_only_the_chosen_heart_is_revealed(self):
        self.p.skills.add("xinzhan")
        self.g.draw(self.p, self.p.max_hp + 1)
        cards = [self.give(self.q, suit=s, dest=[]) for s in ("heart", "spade", "club")]
        self.g.pile.extend(cards)
        self.expect(21214, None, 1, use("xinzhan"))
        self.expect(21215, "xinzhan", 6, move([*ids(cards[:2]), 0, card_id(cards[2])]),
                    move([*ids(cards[1:]), 0, card_id(cards[0])]))
        self.play()
        self.assertIn(cards[0], self.p.hand)
        self.assertEqual(self.g.pile[-2:], cards[1:][::-1])
        public = [data for _, data in self.moves(SPECIAL, HAND, "xinzhan", 2)]
        self.assertEqual(public, [wire.words(ids(cards[:1]))])
        self.assertEqual([data for _, data in self.moves(SPECIAL, SPECIAL, "xinzhan", 2)], public)
        self.assertEqual([data for _, data in self.moves(SPECIAL, PILE, "xinzhan", 2)], [b""])

    def test_yiji_two_recipients_preserve_outer_attack(self):
        self.p.skills.add("yiji")
        self.m.cause, self.m.source = SPELL["duel"], 2
        a, b = self.g.pile[-2:]
        self.expect(21217, "yiji", None, use("yiji"))
        self.expect(21215, "yiji", 11, move(ids([a]), 0, 0), move(ids([a]), 0, 1))
        self.expect(21215, "yiji", 11, move(ids([b]), 0, 2))
        self.g.emit("damaged", self.p, source=self.t, amount=1, action=Action("duel"))
        self.m.sync()
        self.assertEqual((self.q.hand, self.t.hand), ([a], [b]))
        self.assertEqual((self.m.cause, self.m.source), (SPELL["duel"], 2))
        self.assertEqual([body for _, body in self.moves(SPECIAL, HAND, "yiji", 1)],
                         [wire.words(ids([a])), b""])

    def test_bot_qixing_opens_and_closes_one_window(self):
        self.p.skills.add("qixing")
        self.m.trust.add(0)
        self.g.draw(self.p, 4)
        self.expect(21215, "qixing", 24)
        self.g.emit("initial", self.p)
        self.assertEqual((len(self.p.hand), len(self.p.piles["stars"])), (4, 7))
        close = 21261, struct.pack("<BBIBH", 0, 0, 0, 2, 1)
        self.assertEqual(self.clients[2].packets.count(close), 1)

    def test_gongxin_only_selected_card_public_on_top(self):
        self.p.skills.add("gongxin")
        cards = [self.give(self.q, suit=s) for s in ("spade", "heart")]
        self.expect(21214, None, 1, use("gongxin", targets=[1]))
        self.expect(21215, "gongxin", 3, move([card_id(cards[0]), 1]), move([card_id(cards[1]), 1]))
        self.play()
        self.assertEqual(self.g.pile[-1], cards[1])
        self.assertEqual(self.q.hand, cards[:1])
        self.assertEqual([b for _, b in self.moves(HAND, HAND, "gongxin")], [wire.words(ids(cards))])
        self.assertEqual([b for _, b in self.moves(HAND, HAND, "gongxin", 2)], [b""])
        self.assertEqual([b for _, b in self.moves(HAND, PILE, "gongxin", 2)], [wire.words(ids(cards[1:]))])

    def test_qixing_preview_and_exchange_then_dawu(self):
        p = self.p
        p.skills.update(("qixing", "dawu"))
        self.g.emit("phase", p, phase="start")
        hand = [self.give(p) for _ in range(2)]
        stars = [self.give(p, dest=p.piles["stars"]) for _ in range(3)]
        preview = 21261, struct.pack("<BBIB4H", 0, 0, 0, 8, 0, 1, 0, 2)
        close = 21261, struct.pack("<BBIBH", 0, 0, 0, 2, 1)
        self.expect(21215, "qixing", 24, preview, close, option("qixing", ids([hand[0], stars[2]])))
        self.g.emit("after_draw", p)
        self.assertEqual(p.hand, [hand[1], stars[2]])
        self.assertEqual(p.piles["stars"], stars[:2] + hand[:1])
        self.assertIn(preview, self.clients[1].packets)
        self.assertIn(close, self.clients[1].packets)
        self.assertEqual([b for _, b in self.moves(REMOVED, HAND, "qixing", 2)], [b""])
        self.expect(21217, "dawu", None, use("dawu", stars[:2], [0, 2]))
        self.g.emit("phase", p, phase="finish")
        self.assertEqual((p.marks["fog"], self.t.marks["fog"]), (1, 1))
        self.assertEqual(p.piles["stars"], hand[:1])
        self.g.emit("phase", p, phase="start")
        self.assertEqual((p.marks["fog"], self.t.marks["fog"]), (0, 0))

    def test_wait_extension_once_in_play_window(self):
        extend = 21258, b""
        cancel = 21219, struct.pack("<BH", 0, 1)
        for name in ("@dimeng", "@smallyeyan"):
            self.p.turn.clear()
            self.clients[1].packets.clear()
            self.expect(21214, None, 1, extend, extend, cancel)
            self.assertIsNone(self.g.choose(self.p, "play", (Action(name),), True))
            self.assertEqual([data for mid, data in self.clients[1].packets if mid == 21259], [bytes((0, 2, 2))])
