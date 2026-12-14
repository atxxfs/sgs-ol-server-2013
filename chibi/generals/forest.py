"""General definitions from thicket.cpp."""

GENERALS = [
    ("caopi", "wei", 3, False, False, True, "xingshang fangzhu songwei"),
    ("xuhuang", "wei", 4, False, False, False, "duanliang"),
    ("menghuo", "shu", 4, False, False, False, "huoshou zaiqi"),
    ("zhurong", "shu", 4, True, False, False, "juxiang lieren"),
    ("sunjian", "wu", 4, False, False, False, "yinghun"),
    ("lusu", "wu", 3, False, False, False, "haoshi dimeng"),
    ("jiaxu", "qun", 3, False, False, False, "wansha weimu luanwu"),
    ("dongzhuo", "qun", 8, False, False, True, "jiuchi roulin benghuai baonue"),
]

from .common import active, choose_many
from itertools import combinations


def actions(g, p):
    if p.has("dimeng") and not p.used["dimeng"]:
        for a, b in combinations(g.others(p), 2):
            if abs(len(a.hand) - len(b.hand)) <= len(p.cards):
                yield active("dimeng", a, b)
    if p.has("luanwu") and not p.marks["chaos"]:
        yield active("luanwu")


def activate(g, p, s, ts, cost=None):
    if s == "dimeng":
        a, b = ts
        if cost is None:
            count = abs(len(a.hand) - len(b.hand))
            cost = choose_many(g, p, s, p.cards, count, count)
        g.discard_batch(p, cost)
        a.hand, b.hand = b.hand, a.hand
    elif s == "luanwu":
        p.marks["chaos"] = 1
        g.notify("skill_spent", p, skill=s)
        for q in g.others(p):
            if not q.alive:
                continue
            if not g.ask_slash(q, s, source=p) and q.alive:
                g.lose_hp(q, skill=s, source=p)
    else:
        return False
    return True


def yinghun(g, p):
    if not p.lost:
        return
    q = g.target(p, "yinghun", g.others(p), friendly=True)
    if q:
        g.notify("invoked", p, skill="yinghun", target=q)
        more = g.choose(p, "yinghun_choice", ("draw_more", "discard_more"), target=q) == "draw_more"
        g.draw(q, p.lost if more else 1)
        g.drop(q, 1 if more else p.lost, prompt="yinghun_discard", source=p)


def event(g, e, p, d):
    if e == "phase":
        ph = d["phase"]
        if ph == "start" and p.has("yinghun"):
            yinghun(g, p)
        if ph == "draw" and p.has("zaiqi") and p.lost and g.invoke(p, "zaiqi"):
            shown = g.take_many(p.lost)
            g.notify("show_cards", p, cards=shown, skill="zaiqi")
            for c in shown:
                if c.suit == "heart":
                    g.discard.append(c)
                    g.heal(p, source=p, skill="zaiqi")
                else:
                    p.hand.append(c)
            d["cancel"] = True
        if ph == "finish" and p.has("benghuai") and any(q.hp < p.hp for q in g.living):
            g.notify("invoked", p, skill="benghuai")
            if g.choose(p, "benghuai", ("hp", "max_hp")) == "hp":
                g.lose_hp(p, skill="benghuai", source=p)
            else:
                g.change_max_hp(p, -1, skill="benghuai")
                g.check_hp(p, None)
    if e == "draw_count" and p.has("haoshi") and g.invoke(p, "haoshi"):
        d["amount"] += 2
        p.turn["haoshi"] = True
    if e == "after_draw" and p.turn.pop("haoshi", False) and len(p.hand) > 5:
        others = g.others(p)
        n = min(len(q.hand) for q in others)
        q = g.target(
            p,
            "haoshi_give",
            [q for q in others if len(q.hand) == n],
            friendly=True,
            optional=False,
        )
        for c in choose_many(
            g, p, "haoshi_cards", p.hand, len(p.hand) // 2, len(p.hand) // 2
        ):
            g.move(p, c, q.hand, move_skill="haoshi", move_source=p)
    if e == "damaged" and p.has("fangzhu"):
        q = g.target(p, "fangzhu", g.others(p))
        if q:
            g.notify("invoked", p, skill="fangzhu", target=q)
            g.draw(q, p.lost)
            q.face_up = not q.face_up
    if e == "dealt":
        q = d["target"]
        if (
            p.has("lieren")
            and d["direct_slash"]
            and q.alive
            and q.hand
            and p.hand
            and g.invoke(p, "lieren", target=q)
            and g.pindian(p, q, skill="lieren")
        ):
            g.take_from(p, q, p.hand, skill="lieren")
        if p.kingdom == "qun":
            for lord in g.others(p):
                if (
                    lord.has("baonue")
                    and lord.lost
                    and g.invoke(p, "baonue", target=lord)
                ):
                    if (
                        p.suit(g.judge(p, "baonue", lambda c: p.suit(c) == "spade"))
                        == "spade"
                    ):
                        g.heal(lord, source=p, skill="baonue")
    if e == "judged" and p.kingdom == "wei" and not p.red(d["card"]):
        for q in g.others(p):
            if q.has("songwei") and g.invoke(p, "songwei", target=q):
                g.draw(q, 1)
    if e == "death":
        for q in g.living:
            if q.has("xingshang") and p.cards and g.invoke(q, "xingshang", target=p):
                for c in list(p.cards):
                    g.move(p, c, q.hand, move_skill="xingshang", move_source=q)
    if e == "finished_card" and d["action"].name == "savage_assault":
        for q in g.others(p):
            if q.has("juxiang"):
                for c in d["action"].cards:
                    if c in g.discard and c.name == "savage_assault":
                        g.discard.remove(c)
                        q.hand.append(c)
                        g.notify("obtained", q, move_skill="juxiang", move_source=q)
