import struct
import unittest

from chibi import game_protocol as wire
from chibi.cards import deck
from chibi.engine import Game
from chibi.generals import GENERALS
from chibi.match import Match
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
