"""Run from the workspace root with python -m unittest chibi.test_rules."""

import unittest
from collections import Counter
from . import Game, MODES, PHASES, Action
from .cards import PACKS, deck, basic, tricks
from .engine import GameOver, Transfiguration
from .actions import legal_actions
from .generals import GENERALS


def passive(game, p, prompt, options, optional, context):
    return None if optional else options[0]


def room(mode="05p", seed=1):
    g = Game(mode, seed)
    for i in range(g.capacity):
        g.ready(g.join(str(i), passive))
    g.start()
    for p in g.players:
        p.skills.clear()
    return g


def stack(g, p, name):
    c = next(c for c in g.pile if c.name == name)
    g.pile.remove(c)
    p.hand.append(c)
    return c


class TestRules(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual([len(pack) for pack in PACKS.values()], [104, 4, 52])
        self.assertEqual(len({c.id for c in deck()}), 160)
        self.assertEqual(len(deck(True)), 158)
        self.assertTrue(GENERALS["shenlvbu1"][4])

    def test_lobby(self):
        g = Game()
        p = g.join("guest", passive)
        for _ in range(4):
            g.add_ai()
        with self.assertRaises(ValueError):
            g.start()
        g.ready(p)
        g.start()
        with self.assertRaises(ValueError):
            g.ready(p)
        self.assertEqual(
            Counter(q.role for q in g.players),
            Counter(lord=1, loyalist=1, rebel=2, renegade=1),
        )

    def test_phases(self):
        g = room()
        g.step()
        self.assertEqual([x[-1] for x in g.history if x[0] == "phase"], list(PHASES))

    def test_hulao_schedule_and_transform(self):
        g = room("04_1v3")
        self.assertEqual([len(p.hand) for p in g.players], [8, 3, 4, 5])
        order = []
        for _ in range(6):
            g.step()
            order.append(g.players.index(g.current))
        self.assertEqual(order, [1, 0, 2, 0, 3, 0])
        with self.assertRaises(Transfiguration):
            g.damage(g.players[1], g.lord, 5)
        self.assertEqual(
            (g.lord.general, g.lord.hp, g.lord.max_hp), ("shenlvbu2", 4, 4)
        )
        g.step()
        self.assertIs(g.current, g.lord)

    def test_reform(self):
        g = room("04_1v3")
        p = g.players[1]
        g.kill(p, g.lord)
        self.assertEqual((p.alive, p.hp, len(p.hand)), (False, 0, 0))
        for _ in range(6):
            g.index = 1
            g.step()
        self.assertFalse(p.alive)
        self.assertEqual(p.hp + len(p.hand), 6)
        g.index = 1
        g.step()
        self.assertTrue(p.alive)

    def test_counterspell_chain(self):
        g = room()
        p, q, r = g.players[:3]
        for who in g.players:
            g.clear(who, who.hand)

        def counter(game, who, prompt, opts, optional, ctx):
            return (
                opts[0]
                if prompt.startswith("nullification")
                else passive(game, who, prompt, opts, optional, ctx)
            )

        q.controller = r.controller = counter
        stack(g, q, "nullification")
        a = Action("duel", targets=(q,))
        self.assertTrue(tricks.cancelled(g, p, q, a))
        stack(g, q, "nullification")
        stack(g, r, "nullification")
        self.assertFalse(tricks.cancelled(g, p, q, a))

    def test_chain_and_armor(self):
        g = room()
        p, q, t = g.players[:3]
        for who in (q, t):
            who.max_hp = who.hp = 5
            who.chained = True
        c = stack(g, q, "vine")
        g.move(q, c, g.table)
        g.equip_card(q, c)
        g.damage(p, q, nature="fire")
        self.assertEqual((q.hp, t.hp, q.chained, t.chained), (3, 3, False, False))

    def test_judgment_and_skip(self):
        g = room()
        p = g.lord
        c = stack(g, p, "indulgence")
        g.move(p, c, g.table)
        g.table.remove(c)
        p.delayed["indulgence"] = c
        judge = next(x for x in g.pile if x.suit == "club")
        g.pile.remove(judge)
        g.pile.append(judge)
        tricks.judgments(g, p)
        self.assertIn("play", p.turn["skip"])
        self.assertIn(c, g.discard)

    def test_view_as_and_slash_limit(self):
        g = room()
        p = g.lord
        g.clear(p, p.hand)
        p.skills.add("wusheng")
        c = stack(g, p, "peach")
        a = next(
            a for a in legal_actions(g, p) if a.name == "slash" and a.cards == (c,)
        )
        before = a.targets[0].hp
        g.play_action(p, a)
        self.assertEqual(a.targets[0].hp, before - 1)
        stack(g, p, "slash")
        self.assertFalse(any(a.name == "slash" for a in legal_actions(g, p)))

    def test_renegade_final(self):
        g = room()
        for p in g.players:
            if p.role in ("rebel", "loyalist"):
                g.kill(p, None)
        with self.assertRaises(GameOver):
            g.kill(g.lord, None)
        self.assertEqual(g.result["side"], "renegade")

    def test_seeded_matches_conserve_every_card(self):
        for mode in MODES:
            for seed in (0, 1, 13):
                with self.subTest(mode=mode, seed=seed):
                    g = Game(mode, seed)
                    for _ in range(g.capacity):
                        g.add_ai()
                    g.start()
                    expected = set(deck(g.hulao))
                    while g.state == "playing":
                        g.step()
                        zones = (
                            g.pile
                            + g.discard
                            + g.table
                            + [c for p in g.players for c in p.area]
                        )
                        zones += [
                            c
                            for p in g.players
                            for pile in p.piles.values()
                            for c in pile
                        ]
                        self.assertEqual(set(zones), expected)
                        self.assertEqual(len(zones), len(expected))
                    self.assertIn("side", g.result)
