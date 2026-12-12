"""General definitions from wind.cpp."""

GENERALS = [
    ("xiahouyuan", "wei", 4, False, False, False, "shensu"),
    ("caoren", "wei", 4, False, False, False, "jushou"),
    ("huangzhong", "shu", 4, False, False, False, "liegong"),
    ("weiyan", "shu", 4, False, False, False, "kuanggu"),
    ("zhangjiao", "qun", 3, False, False, True, "guidao leiji huangtian"),
    ("zhoutai", "wu", 4, False, False, False, "buqu"),
    ("xiaoqiao", "wu", 3, True, False, False, "hongyan tianxiang"),
    ("yuji", "qun", 3, False, False, False, "guhuo"),
]

from .common import active, skip
from ..cards import SLASH, SLOTS
from ..model import Action
from ..cards.basic import slash


def actions(g, p):
    if (
        p.kingdom == "qun"
        and not p.used["huangtian"]
        and any(c.name in ("jink", "lightning") for c in p.hand)
    ):
        for q in g.others(p):
            if q.has("huangtian"):
                yield active("huangtian", q)


def activate(g, p, s, ts):
    if s != "huangtian":
        return False
    c = g.choose(p, s, [c for c in p.hand if c.name in ("jink", "lightning")])
    g.move(p, c, ts[0].hand)
    return True


def event(g, e, p, d):
    if e == "phase":
        ph = d["phase"]
        if p.has("shensu") and (
            ph == "judge" or ph == "play" and any(c.name in SLOTS for c in p.cards)
        ):
            targets = [q for q in g.others(p) if q.hand or not q.has("kongcheng")]
            q = g.target(p, "shensu", targets)
            if q:
                if ph == "judge":
                    skip(p, "draw")
                else:
                    g.drop(p, 1, [c for c in p.cards if c.name in SLOTS])
                slash(g, p, q, Action("slash", skill="shensu"))
                d["cancel"] = True
        if ph == "finish" and p.has("jushou") and g.invoke(p, "jushou"):
            g.draw(p, 3)
            p.face_up = not p.face_up
    if (
        e == "dealt"
        and p.has("kuanggu")
        and d["target"].alive
        and g.distance(p, d["target"]) <= 1
    ):
        g.heal(p, d["amount"])
    if e == "responded" and d["action"].name == "jink" and p.has("leiji"):
        q = g.target(p, "leiji", g.living)
        if q and q.suit(g.judge(q, "leiji", lambda c: q.suit(c) != "spade")) == "spade":
            g.damage(p, q, 2, "thunder")
    if e == "before_damage" and p.has("tianxiang"):
        cost = [c for c in p.hand if p.suit(c) == "heart"]
        c = g.choose(p, "tianxiang", cost, True)
        if c:
            q = g.target(p, "tianxiang_target", g.others(p), optional=False)
            g.move(p, c, g.discard, reason="discard")
            d["cancel"] = True
            g.damage(
                d["source"], q, d["amount"], d["nature"], d["action"], d["chain"], True
            )
            if q.alive:
                g.draw(q, q.lost)
    if e == "dying" and p.has("buqu") and g.invoke(p, "buqu"):
        pile = p.piles["buqu"]
        while len(pile) < 1 - p.hp:
            pile.append(g.take())
        p.turn["survive"] = len({c.rank for c in pile}) == len(pile)
    if e == "healed" and p.has("buqu"):
        pile = p.piles["buqu"]
        while len(pile) > max(0, 1 - p.hp):
            c = g.choose(p, "buqu_remove", pile)
            g.move(p, c, g.discard)
