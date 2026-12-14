"""General definitions from wind.cpp."""
from itertools import combinations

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


def activate(g, p, s, ts, cost=None):
    if s != "huangtian":
        return False
    c = cost[0] if cost else g.choose(p, s, [c for c in p.hand if c.name in ("jink", "lightning")])
    g.move(p, c, ts[0].hand)
    return True


def event(g, e, p, d):
    if e == "phase":
        ph = d["phase"]
        if p.has("shensu") and (
            ph == "judge" or ph == "play" and any(c.name in SLOTS for c in p.cards)
        ):
            targets = [q for q in g.others(p) if q.hand or not q.has("kongcheng")]
            costs = [()] if ph == "judge" else [(c,) for c in p.cards if c.name in SLOTS]
            choice = g.choose(p, "shensu", (cost + (q,) for cost in costs for q in targets), True)
            if choice:
                *paid, q = choice
                g.notify("invoked", p, skill="shensu", target=q, cards=paid)
                if ph == "judge":
                    skip(p, "draw")
                else:
                    g.move(p, paid[0], g.discard, reason="discard")
                slash(g, p, q, Action("slash", skill="shensu"))
                d["cancel"] = True
        if ph == "finish" and p.has("jushou") and g.invoke(p, "jushou"):
            g.draw(p, 3)
            p.face_up = not p.face_up
    if (
        e == "dealt"
        and p.has("kuanggu")
        and p.lost
        and d["nearby"]
    ):
        g.notify("invoked", p, skill="kuanggu")
        g.heal(p, d["amount"], p, skill="kuanggu")
    if e == "responded" and d["action"].name == "jink" and p.has("leiji"):
        q = g.target(p, "leiji", g.living)
        if q:
            g.notify("invoked", p, skill="leiji", target=q)
            if q.suit(g.judge(q, "leiji", lambda c: q.suit(c) != "spade", harmful=True)) == "spade":
                g.damage(p, q, 2, "thunder", skill="leiji")
    if e == "before_damage" and p.has("tianxiang"):
        cost = [c for c in p.hand if p.suit(c) == "heart"]
        choice = g.choose(p, "tianxiang", ((c, q) for c in cost for q in g.others(p)), True,
                          source=d["source"])
        if choice:
            c, q = choice
            if c.suit == "spade":
                g.notify("invoked", p, skill="hongyan")
            g.notify("invoked", p, skill="tianxiang", cards=(c,), target=q)
            g.move(p, c, g.discard, reason="discard")
            d["cancel"] = True
            g.damage(
                d["source"], q, d["amount"], d["nature"], d["action"], d["chain"], True,
                skill=d.get("skill"),
            )
            if q.alive:
                g.draw(q, q.lost)
    if e == "dying" and p.has("buqu") and g.invoke(p, "buqu"):
        pile = p.piles["buqu"]
        added = g.take_many(max(0, 1 - p.hp - len(pile)))
        pile.extend(added)
        g.notify("buqu_added", p, cards=added)
        p.turn["survive"] = len({c.rank for c in pile}) == len(pile)
    if e == "healed" and p.has("buqu"):
        pile = p.piles["buqu"]
        count = len(pile) - max(0, 1 - p.hp)
        if count > 0:
            removed = g.choose(p, "buqu_remove", combinations(pile, count), source=p)
            for c in removed:
                pile.remove(c)
            g.discard.extend(removed)
            g.notify("buqu_removed", p, cards=removed)
            if p in g.dying and p.hp <= 0 and len({c.rank for c in pile}) == len(pile):
                p.turn["survive"] = True
