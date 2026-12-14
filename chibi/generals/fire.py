"""General definitions from firepackage.cpp."""

GENERALS = [
    ("xunyu", "wei", 3, False, False, False, "quhu jieming"),
    ("dianwei", "wei", 4, False, False, False, "qiangxi"),
    ("wolong", "shu", 3, False, False, False, "huoji kanpo bazhen"),
    ("pangtong", "shu", 3, False, False, False, "lianhuan niepan"),
    ("taishici", "wu", 4, False, False, False, "tianyi"),
    ("yuanshao", "qun", 4, False, False, True, "luanji xueyi"),
    ("shuangxiong", "qun", 4, False, False, False, "shuangxiong"),
    ("pangde", "qun", 4, False, False, False, "mengjin mashu"),
]

from .common import active, take_judgment
from ..cards import WEAPONS


def actions(g, p):
    for s in ("quhu", "tianyi", "qiangxi"):
        if not p.has(s) or p.used[s]:
            continue
        for q in g.others(p):
            if (
                s == "qiangxi"
                and g.distance(p, q) <= g.reach(p)
                or s != "qiangxi"
                and p.hand
                and q.hand
                and (s != "quhu" or q.hp > p.hp)
            ):
                yield active(s, q)


def activate(g, p, s, ts, cost=None):
    if s not in ("quhu", "tianyi", "qiangxi"):
        return False
    q = ts[0]
    if s == "qiangxi":
        weapons = [
            c
            for c in p.cards
            if c.name in WEAPONS
            and (c not in p.equip.values() or g.distance(p, q) <= 1)
        ]
        c = g.choose(p, s, weapons, True) if cost is None else next(iter(cost), None)
        if c:
            g.move(p, c, g.discard, reason="discard")
        else:
            g.lose_hp(p, skill=s, source=p)
        g.damage(p, q, skill=s)
    elif s == "tianyi":
        if g.pindian(p, q):
            p.turn["tianyi"] = True
        else:
            p.turn["tianyi_lost"] = p.turn["no_slash"] = True
    elif g.pindian(p, q):
        t = g.target(
            p,
            s,
            [t for t in g.others(q) if g.distance(q, t) <= g.reach(q)],
            optional=False,
        )
        if t:
            g.damage(q, t, skill=s)
    else:
        g.damage(q, p, skill=s)
    return True


def event(g, e, p, d):
    if (e == "phase" and d["phase"] == "discard" and p.has("xueyi")
            and len(p.hand) > max(0, p.hp) and any(q.kingdom == "qun" for q in g.others(p))):
        g.notify("invoked", p, skill="xueyi")
    if (
        e == "dying"
        and p.hp <= 0
        and p.has("niepan")
        and not p.marks["nirvana"]
        and g.invoke(p, "niepan")
    ):
        p.marks["nirvana"] = 1
        g.notify("skill_spent", p, skill="niepan")
        g.clear(p, p.area)
        p.face_up = True
        p.chained = False
        g.heal(p, min(3, p.max_hp) - p.hp, source=p, skill="niepan")
        g.draw(p, 3)
    if (
        e == "phase"
        and d["phase"] == "draw"
        and p.has("shuangxiong")
        and g.invoke(p, "shuangxiong")
    ):
        c = g.judge(p, "shuangxiong", lambda c: True)
        take_judgment(g, p, c, p.hand)
        p.turn["shuangxiong"] = p.suit(c)
        d["cancel"] = True
    if e == "damaged" and p.has("jieming"):
        for _ in range(d["amount"]):
            q = g.target(p, "jieming", g.living, friendly=True)
            if q:
                g.notify("invoked", p, skill="jieming", target=q)
                g.draw(q, min(5, q.max_hp) - len(q.hand))
