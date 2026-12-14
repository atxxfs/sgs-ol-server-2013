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
from ..cards import BASIC, SLASH, SLOTS, category, equipment
from ..cards.basic import slash
from ..model import Action


def actions(g, p):
    others = g.others(p)
    for s in ("xianzhen", "mingce", "ganlu", "xinzhan", "jujian", "xuanhuo"):
        if not p.has(s) or p.used[s]:
            continue
        if s == "ganlu":
            for a, b in combinations(g.living, 2):
                if (a.equip or b.equip) and abs(len(a.equip) - len(b.equip)) <= p.lost:
                    yield active(s, a, b) if a.equip else active(s, b, a)
        elif s == "mingce":
            # The client picks the gift, recipient and Slash target together.
            # Giving away a defensive horse changes the recipient's range to us.
            for c in p.cards:
                if c.name not in SLASH and c.name not in SLOTS:
                    continue
                for q in others:
                    targets = [t for t in g.others(q)
                               if g.distance(q, t, without=c) <= g.reach(q)
                               and (t.hand or not t.has("kongcheng"))]
                    if not targets:
                        yield Action("@mingce", (c,), (q,))
                    for t in targets:
                        yield Action("@mingce", (c,), (q, t))
        elif s == "xinzhan":
            if len(p.hand) > p.max_hp:
                yield active(s)
        else:
            for q in others:
                if (
                    s == "xianzhen"
                    and p.hand
                    and q.hand
                    or s == "jujian"
                    or s == "xuanhuo"
                    and any(p.suit(c) == "heart" for c in p.hand)
                ):
                    yield active(s, q)


def activate(g, p, s, ts, cost=None):
    q = ts[0] if ts else p
    if s == "xinzhan":
        peek(g, p, 3, True)
    elif s == "xianzhen":
        if g.pindian(p, q):
            p.turn["xianzhen"] = q
        else:
            p.turn["xianzhen_lost"] = p.turn["no_slash"] = True
    elif s == "jujian":
        if cost is None:
            cost = choose_many(g, p, s, p.cards, 1, 3)
        g.discard_batch(p, cost)
        g.draw(q, len(cost))
        if len(cost) == 3 and len({category(c.name) for c in cost}) == 1:
            g.heal(p, source=p, skill=s)
    elif s == "xuanhuo":
        c = cost[0] if cost else g.choose(p, s, [c for c in p.hand if p.suit(c) == "heart"])
        g.move(p, c, q.hand)
        x = g.take_from(p, q, p.hand, skill=s)
        t = g.choose(p, "xuanhuo_give", g.others(q), friendly=True, target=q, card=x)
        if x and t and t is not p:
            g.move(p, x, t.hand)
    elif s == "ganlu":
        equipment.exchange(g, p, q, ts[1])
    elif s == "mingce":
        c = cost[0] if cost else g.choose(p, s, [c for c in p.cards if c.name in SLASH or c.name in SLOTS])
        g.move(p, c, q.hand)
        t = ts[1] if len(ts) == 2 else None
        if t and t.alive and g.choose(q, "mingce_slash", (True,), True, source=p, target=t):
            slash(g, q, t, Action("slash", targets=(t,), skill=s))
        else:
            g.draw(q, 1)
    else:
        return False
    return True


def event(g, e, p, d):
    if e in ("judged", "lost") and (e == "judged" or d["reason"] == "discard"):
        batch = d.get("batch", (d["card"],))
        if d["card"] == batch[-1]:
            for q in g.others(p):
                clubs = [c for c in batch if c.suit == "club" and c in g.discard]
                if q.has("luoying") and clubs and g.invoke(q, "luoying", target=p):
                    picked = clubs if len(clubs) == 1 else choose_many(g, q, "luoying_cards", clubs, 1, len(clubs))
                    for c in picked:
                        g.discard.remove(c)
                        q.hand.append(c)
                    g.notify("obtained", q, move_skill="luoying", move_source=q)
    if (e == "healed" and p.has("enyuan") and d["source"]
            and d["source"].alive and d["source"] is not p):
        g.notify("invoked", p, skill="enyuan", target=d["source"])
        g.draw(d["source"], d["amount"])
        g.notify("obtained", d["source"], move_skill="enyuan", move_source=p)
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
            g.notify("invoked", p, skill="zhichi")
        q = d["source"]
        if p.has("enyuan") and q and q.alive and q is not p:
            g.notify("invoked", p, skill="enyuan", target=q)
            c = g.choose(q, "enyuan", [x for x in q.hand if q.suit(x) == "heart"],
                         True, source=p, target=p)
            if c:
                if c.suit == "spade":
                    g.notify("invoked", q, skill="hongyan")
                g.move(q, c, p.hand, reason="transfer", move_skill="enyuan", move_source=p)
            else:
                g.lose_hp(q, skill="enyuan", source=p)
    if e == "dying" and p.hand:
        for q in g.order():
            if p.hp <= 0 and p.hand and q.has("buyi") and g.invoke(q, "buyi", target=p):
                c = g.choose(q, "buyi_show", p.hand if q is p else ("hand",), target=p, source=q)
                if c == "hand":
                    c = g.rng.choice(p.hand)
                g.notify("shown", p, card=c, skill="buyi")
                if c.name not in BASIC:
                    g.move(p, c, g.discard, reason="discard", move_skill="buyi", move_source=q)
                    g.heal(p, 1, q, skill="buyi")
    if e == "dealt" and p.has("pojun") and d["direct_slash"]:
        q = d["target"]
        if q.alive and g.invoke(p, "pojun", target=q):
            g.draw(q, min(5, q.hp))
            q.face_up = not q.face_up
    if e == "death" and p.has("huilei") and d["source"]:
        killer = d["source"]
        g.notify("invoked", p, skill="huilei", target=killer)
        g.discard_batch(killer, killer.cards, move_skill="huilei", move_source=p)
    if p.alive and p.has("xuanfeng") and (
        e == "lost" and d["zone"] == "equip" and d.get("last_in_batch", True)
        or e == "discarded" and p.turn.get("discarded_hand_count", 0) >= 2
    ):
        for i in range(2):
            targets = [q for q in g.others(p) if q.cards]
            q = g.choose(p, "xuanfeng", targets, True, again=bool(i))
            if q is None:
                break
            if i == 0:
                g.notify("invoked", p, skill="xuanfeng", target=q)
            g.take_from(p, q, g.discard, skill="xuanfeng")
