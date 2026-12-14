import struct
import unittest

from chibi import game_protocol as wire
from chibi.engine import Game, GameOver
from chibi.match import DISCARD, HAND, NONE, PILE, POSITION, SHUFFLE, SPECIAL, Match
from test_game_protocol import TableClient


class ShuffleTest(unittest.TestCase):
    def table(self, remaining=0, mode="05p"):
        g = self.game = Game(mode, 7)
        for _ in range(g.capacity):
            g.add_ai()
        g.assign_roles()
        for p in g.players:
            g.set_general(p, "caocao", True)
        self.p = g.players[0]
        g.pile = g.pile[:remaining + 5]
        self.owner, self.other = TableClient(), TableClient()
        self.match = Match(g, {0: self.owner, 1: self.other}, 1)
        self.match.revealed = True
        g.observer = self.match.event
        g.discard, g.pile = g.pile[remaining:], g.pile[:remaining]
        self.match.sync()
        self.owner.packets.clear()
        self.other.packets.clear()

    @staticmethod
    def shuffle(n):
        return 21209, wire.MOVE.pack(0, SHUFFLE, NONE, NONE, POSITION, POSITION, NONE, 0, n, 0)

    def test_new_order_and_first_draw_are_hidden(self):
        self.table()
        self.game.draw(self.p, 1)
        self.match.sync()
        header = (PILE, HAND, NONE, 0, POSITION, POSITION, NONE, 0, 1)
        ids = wire.words([wire.card_id(self.p.hand[0])])
        self.assertEqual(self.owner.packets, [self.shuffle(5), (21209, wire.MOVE.pack(*header, 1) + ids)])
        self.assertEqual(self.other.packets, [self.shuffle(5), (21209, wire.MOVE.pack(*header, 0))])
        self.assertEqual(self.match.discard_packet, bytes(4))
        self.assertTrue(all(self.match.positions[c] == (PILE, NONE) for c in self.game.pile))

    def test_draw_spanning_shuffle_finishes_old_moves_first(self):
        self.table(2)
        g = self.game
        self.p.hand.append(g.discard.pop())
        self.match.sync()
        self.other.packets.clear()
        g.discard.append(self.p.hand.pop())
        g.draw(self.p, 4)
        self.match.sync()
        moves = [wire.MOVE.unpack_from(data) for mid, data in self.other.packets if mid == 21209]
        self.assertEqual([(m[0], m[1], m[8], m[9]) for m in moves], [
            (HAND, DISCARD, 1, 1), (PILE, HAND, 2, 0), (0, SHUFFLE, 5, 0), (PILE, HAND, 2, 0)])
        self.assertEqual(len(g.pile), 3)

    def test_private_reveal_spanning_shuffle_counts_old_cards_once(self):
        self.table(2)
        cards = self.game.take_many(4)
        self.game.notify("show_cards", self.p, skill="guanxing", cards=cards)
        self.assertEqual(self.other.packets[0], self.shuffle(7))
        mid, body = self.other.packets[1]
        move = wire.MOVE.unpack(body)
        self.assertEqual((mid, move[0], move[1], move[8], move[9]), (21209, PILE, SPECIAL, 4, 0))
        self.assertEqual(wire.MOVE.unpack(self.other.packets[0][1])[8] - move[8], len(self.game.pile))
        self.assertEqual(self.owner.packets[1][1][wire.MOVE.size:], wire.words(list(map(wire.card_id, cards))))

    def test_hulao_last_shuffle_warns_once_and_draw_game_does_not_shuffle(self):
        self.table(mode="04_1v3")
        self.game.draw(self.p, 5)
        self.assertEqual(self.other.packets, [self.shuffle(5), (21251, struct.pack("<B?Bi", 1, True, 1, 2))])
        self.game.discard.extend(self.p.hand)
        self.p.hand.clear()
        with self.assertRaises(GameOver):
            self.game.take()
        self.assertEqual(self.game.result["side"], "draw")
        self.assertEqual(len(self.other.packets), 2)


if __name__ == "__main__":
    unittest.main()
