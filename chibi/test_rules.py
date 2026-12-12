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

class TestClientRules(unittest.TestCase):
    def setUp(self):
        self.g = room()
        self.p, self.q, self.t = self.g.players[:3]

    def test_general_pool_and_retained_forms(self):
        removed = set("zhibasunquan wuxingzhuge sujiang sujiangf shenzhaoyun shensimayi yangxiu sp_guanyu zuocif".split())
        self.assertTrue(removed.isdisjoint(GENERALS))
        for mode in MODES:
            self.assertTrue(removed.isdisjoint(Game(mode).general_pool))
        for name, skills in {
            "sunshangxiang": "jieyin xiaoji", "diaochan": "lijian biyue",
            "caiwenji": "beige duanchang", "sp_diaochan": "lijian biyue",
        }.items():
            self.assertEqual(GENERALS[name][-1], skills)

    def test_chain_two_targets_and_recast(self):
        g, p, q, t = self.g, self.p, self.q, self.t
        for expected in (True, False):
            c = stack(g, p, "iron_chain")
            a = next(a for a in legal_actions(g, p) if a.cards == (c,) and a.targets == (q, t))
            g.play_action(p, a)
            self.assertEqual((q.chained, t.chained), (expected, expected))
        c = stack(g, p, "iron_chain")
        count = len(p.hand)
        g.play_action(p, Action("iron_chain", (c,)))
        self.assertEqual(len(p.hand), count)

    def test_xuanfeng_after_discard_and_equipment_loss(self):
        g, p, q, t = self.g, self.p, self.q, self.t
        p.skills.add("xuanfeng")
        choices = iter((q, t, q, q))
        def choose(game, who, prompt, opts, optional, ctx):
            return next(choices) if prompt == "xuanfeng" else passive(game, who, prompt, opts, optional, ctx)
        p.controller = choose
        before = len(q.hand), len(t.hand), q.hp, t.hp
        p.phase = "discard"
        g.drop(p, 2, p.hand)
        g.emit("discarded", p, cards=[])
        self.assertEqual((len(q.hand), len(t.hand)), (before[0] - 1, before[1] - 1))
        p.phase = "inactive"
        c = stack(g, p, "crossbow")
        g.play_action(p, Action(c.name, (c,)))
        g.move(p, c, g.discard)
        self.assertEqual((len(q.hand), len(t.hand), q.hp, t.hp),
                         (before[0] - 3, before[1] - 1, *before[2:]))

    def test_tuxi_resolves_before_next_reply(self):
        g, p, q, t = self.g, self.p, self.q, self.t
        p.skills.add("tuxi")
        sizes = []
        def choose(game, who, prompt, opts, optional, ctx):
            if prompt == "tuxi":
                sizes.append(len(p.hand))
                if len(sizes) == 2:
                    self.assertNotIn(q, opts)
                    return t
                return q
            return passive(game, who, prompt, opts, optional, ctx)
        p.controller = choose
        self.assertTrue(g.emit("phase", p, phase="draw")["cancel"])
        self.assertEqual(sizes, [len(p.hand) - 2, len(p.hand) - 1])

    def test_yiji_private_cards_order_group_and_keep(self):
        g, p, q = self.g, self.p, self.q
        p.skills.add("yiji")
        cards = list(reversed(g.pile[-4:]))
        def choose(game, who, prompt, opts, optional, ctx):
            if prompt == "yiji":
                return True
            if prompt == "yiji_cards":
                visible = ctx["visible_cards"]
                if visible == tuple(cards[:2]):
                    return (cards[1],)
                if visible == tuple(cards[2:]):
                    return visible
                return None
            if prompt == "yiji_give":
                self.assertNotIn(p, opts)
                return q
            return passive(game, who, prompt, opts, optional, ctx)
        p.controller = choose
        g.emit("damaged", p, source=q, amount=2, action=None)
        self.assertIn(cards[0], p.hand)
        self.assertEqual(q.hand[-3:], cards[1:])

    def test_liuli_recalculates_after_cost(self):
        g, p, q, t = self.g, self.p, self.q, self.t
        distant = g.players[3]
        q.skills.add("liuli")
        weapon = stack(g, q, "blade")
        g.play_action(q, Action(weapon.name, (weapon,)))
        hand = q.hand[0]
        def choose(game, who, prompt, opts, optional, ctx):
            if prompt == "liuli":
                self.assertNotIn((weapon, distant), opts)
                self.assertIn((weapon, t), opts)
                self.assertIn((hand, distant), opts)
                return (weapon, t)
            return passive(game, who, prompt, opts, optional, ctx)
        q.controller = choose
        hp = t.hp
        basic.slash(g, p, q, Action("slash"))
        self.assertEqual(t.hp, hp - 1)
        horse = stack(g, q, "chitu")
        g.play_action(q, Action(horse.name, (horse,)))
        self.assertEqual(g.distance(q, distant), 1)
        self.assertEqual(g.distance(q, distant, without=horse), 2)
        self.assertEqual(g.distance(q, t, without=horse), 1)

    def test_kuanggu_distance_on_lethal_damage(self):
        g, p, q = self.g, self.p, self.q
        p.skills.add("kuanggu")
        p.hp = 1
        q.hp = 1
        q.role = "rebel"
        g.players[3].role = "rebel"
        g.damage(p, q, 2)
        self.assertFalse(q.alive)
        self.assertEqual(p.hp, 3)

    def test_shuangxiong_four_judgment_suits(self):
        from .actions import forms
        g, p = self.g, self.p
        p.skills.add("shuangxiong")
        p.controller = lambda g, p, k, o, opt, ctx: True if k == "shuangxiong" else passive(g, p, k, o, opt, ctx)
        for suit in ("spade", "club", "heart", "diamond"):
            judge = next(c for c in g.pile if c.suit == suit)
            g.pile.remove(judge)
            g.pile.append(judge)
            g.emit("phase", p, phase="draw")
            self.assertEqual(p.turn["shuangxiong"], suit)
            costs = {a.cards[0] for a in forms(g, p) if a.skill == "shuangxiong"}
            self.assertEqual(costs, {c for c in p.hand if p.red(c) != p.red(judge)})

    def test_zhiji_choice_precedes_max_hp_change(self):
        g, p = self.g, self.p
        p.skills.add("zhiji")
        g.clear(p, p.hand)
        p.hp, p.max_hp = 3, 4
        def choose(game, who, prompt, opts, optional, ctx):
            if prompt == "zhiji_recover":
                self.assertEqual((p.hp, p.max_hp), (3, 4))
                return True
            return passive(game, who, prompt, opts, optional, ctx)
        p.controller = choose
        g.emit("phase", p, phase="start")
        self.assertEqual((p.hp, p.max_hp, p.hand), (3, 3, []))
        self.assertTrue(p.has("guanxing"))

    def test_guzheng_optional_remainder(self):
        g, p, q = self.g, self.p, self.q
        q.skills.add("guzheng")
        for obtain in (False, True):
            a, b = g.drop(p, 2, p.hand)
            def choose(game, who, prompt, opts, optional, ctx):
                if prompt == "guzheng":
                    return a
                if prompt == "guzheng_obtain":
                    self.assertIn(a, p.hand)
                    return True if obtain else None
                return passive(game, who, prompt, opts, optional, ctx)
            q.controller = choose
            g.emit("discarded", p, cards=[a, b])
            self.assertIn(b, q.hand if obtain else g.discard)

    def test_gongxin_private_view_with_and_without_hearts(self):
        g, p, q = self.g, self.p, self.q
        g.clear(q, q.hand)
        p.skills.add("gongxin")
        seen = []
        def choose(game, who, prompt, opts, optional, ctx):
            if prompt == "gongxin":
                seen.append(ctx["visible_cards"])
                self.assertEqual(tuple(c for c in opts if c), tuple(c for c in q.hand if q.suit(c) == "heart"))
                return opts[0]
            return passive(game, who, prompt, opts, optional, ctx)
        p.controller = choose
        for suit in ("club", "heart"):
            c = next(c for c in g.pile if c.suit == suit)
            g.pile.remove(c)
            q.hand.append(c)
            before = tuple(q.hand)
            g.play_action(p, Action("@gongxin", targets=(q,)))
            self.assertEqual(seen[-1], before)
            self.assertEqual(c in q.hand, suit == "club")

    def test_weidi_tracks_ruoyu_and_loss(self):
        g, lord, p = self.g, self.p, self.q
        g.set_general(lord, "liushan", True)
        g.set_general(p, "yuanshu", True)
        self.assertTrue(p.has("ruoyu"))
        self.assertFalse(p.has("jijiang"))
        lord.hp = 1
        g.emit("phase", lord, phase="start")
        self.assertTrue(p.has("jijiang"))
        lord.skills.clear()
        self.assertFalse(p.has("jijiang"))
        lord.skills.add("hujia")
        self.assertTrue(p.has("hujia"))
        p.skills.remove("weidi")
        self.assertFalse(p.has("hujia"))
