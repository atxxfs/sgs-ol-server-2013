"""General definitions from yjcm-package.cpp."""

GENERALS = [
    ("caozhi", "wei", 3, False, False, False, "luoying jiushi"),
    ("yujin", "wei", 4, False, False, False, "yizhong"),
    ("xushu", "shu", 3, False, False, False, "wuyan jujian"),
    ("masu", "shu", 3, False, False, False, "xinzhan huilei"),
    ("fazheng", "shu", 3, False, False, False, "enyuan xuanhuo"),
    ("lingtong", "wu", 4, False, False, False, "xuanfeng"),
    ("xusheng", "wu", 4, False, False, False, "pojun"),
    ("wuguotai", "wu", 3, True, False, False, "ganlu buyi"),
    ("chengong", "qun", 3, False, False, False, "zhichi mingce"),
    ("gaoshun", "qun", 4, False, False, False, "xianzhen jiejiu"),
]

from itertools import combinations
from .common import active, choose_many, peek
from ..cards import BASIC, SLASH, SLOTS, category
from ..cards.basic import slash
from ..model import Action


def actions(g, p):
    others = g.others(p)
    for s in ("xianzhen", "mingce", "ganlu", "xinzhan", "jujian", "xuanhuo"):
        if not p.has(s) or p.used[s]:
            continue
        if s == "ganlu":
            for a, b in combinations(g.living, 2):
                if abs(len(a.equip) - len(b.equip)) <= p.lost:
                    yield active(s, a, b)
        elif s == "xinzhan":
            if len(p.hand) > p.max_hp:
                yield active(s)
        else:
            for q in others:
                if (
                    s == "xianzhen"
                    and p.hand
                    and q.hand
                    or s == "mingce"
                    and any(c.name in SLASH or c.name in SLOTS for c in p.cards)
                    or s == "jujian"
                    and p.cards
                    or s == "xuanhuo"
                    and any(p.suit(c) == "heart" for c in p.hand)
                ):
                    yield active(s, q)


def activate(g, p, s, ts):
    q = ts[0] if ts else p
    if s == "xinzhan":
        peek(g, p, 3, True)
    elif s == "xianzhen":
        if g.pindian(p, q):
            p.turn["xianzhen"] = q
        else:
            p.turn["no_slash"] = True
    elif s == "jujian":
        cost = choose_many(g, p, s, p.cards, 1, 3)
        g.clear(p, cost)
        g.draw(q, len(cost))
        if len(cost) == 3 and len({category(c.name) for c in cost}) == 1:
            g.heal(p)
    elif s == "xuanhuo":
        c = g.choose(p, s, [c for c in p.hand if p.suit(c) == "heart"])
        g.move(p, c, q.hand)
        x = g.take_from(p, q, p.hand)
        t = g.target(p, "xuanhuo_give", g.others(q), friendly=True, optional=False)
        if x and t is not p:
            g.move(p, x, t.hand)
    elif s == "ganlu":
        t = ts[1]
        left, right = list(q.equip.values()), list(t.equip.values())
        for owner, group in ((q, left), (t, right)):
            for c in group:
                g.move(owner, c, g.table)
        for owner, group in ((q, right), (t, left)):
            for c in group:
                g.equip_card(owner, c)
    elif s == "mingce":
        c = g.choose(p, s, [c for c in p.cards if c.name in SLASH or c.name in SLOTS])
        g.move(p, c, q.hand)
        t = g.target(
            p,
            "mingce_attack",
            [
                t
                for t in g.others(q)
                if g.distance(q, t) <= g.reach(q) and (t.hand or not t.has("kongcheng"))
            ],
        )
        if t and g.invoke(q, "mingce_slash", target=t):
            slash(g, q, t, Action("slash", skill=s))
        else:
            g.draw(q, 1)
    else:
        return False
    return True


def event(g, e, p, d):
    if e in ("judged", "lost") and (e == "judged" or d["reason"] == "discard"):
        c = d["card"]
        if c.suit == "club" and c in g.discard:
            for q in g.others(p):
                if q.has("luoying") and g.invoke(q, "luoying"):
                    g.discard.remove(c)
                    q.hand.append(c)
                    break
    if e == "healed" and p.has("enyuan") and d["source"] and d["source"] is not p:
        g.draw(d["source"], d["amount"])
    if e == "before_damage" and p.has("jiushi"):
        p.turn["jiushi_down"] = not p.face_up
    if e == "damaged":
        if (
            p.has("jiushi")
            and p.turn.pop("jiushi_down", False)
            and g.invoke(p, "jiushi_flip")
        ):
            p.face_up = True
        if p.has("zhichi") and p is not g.current:
            p.turn["zhichi"] = True
        q = d["source"]
        if p.has("enyuan") and q and q.alive and q is not p:
            c = g.choose(q, "enyuan", [x for x in q.hand if q.suit(x) == "heart"], True)
            if c:
                g.move(q, c, p.hand)
            else:
                g.lose_hp(q)
    if e == "dying" and p.hand:
        for q in g.order():
            if p.hp <= 0 and p.hand and q.has("buyi") and g.invoke(q, "buyi", target=p):
                c = g.choose(p, "buyi_show", p.hand) if q is p else g.rng.choice(p.hand)
                if c.name not in BASIC:
                    g.move(p, c, g.discard, reason="discard")
                    g.heal(p, 1, q)
    if e == "dealt" and p.has("pojun") and d["action"] and d["action"].name in SLASH:
        q = d["target"]
        if q.alive and g.invoke(p, "pojun", target=q):
            g.draw(q, min(5, q.hp))
            q.face_up = not q.face_up
    if e == "death" and p.has("huilei") and d["source"]:
        g.clear(d["source"], d["source"].cards)
    if p.alive and p.has("xuanfeng") and (
        e == "lost" and d["zone"] == "equip"
        or e == "discarded" and p.turn.get("discarded_hand_count", 0) >= 2
    ):
        for i in range(2):
            targets = [q for q in g.others(p) if q.cards]
            q = g.target(p, "xuanfeng", targets, optional=(i == 0))
            if q is None:
                break
            g.take_from(p, q, g.discard)
