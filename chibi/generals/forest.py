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
from ..cards import SLASH
from ..cards.basic import slash


def actions(g, p):
    if p.has("dimeng") and not p.used["dimeng"]:
        for a, b in combinations(g.others(p), 2):
            if abs(len(a.hand) - len(b.hand)) <= len(p.cards):
                yield active("dimeng", a, b)
    if p.has("luanwu") and not p.marks["chaos"]:
        yield active("luanwu")


def activate(g, p, s, ts):
    if s == "dimeng":
        a, b = ts
        g.drop(p, abs(len(a.hand) - len(b.hand)))
        a.hand, b.hand = b.hand, a.hand
    elif s == "luanwu":
        p.marks["chaos"] = 1
        for q in g.others(p):
            if not q.alive:
                continue
            others = g.others(q)
            dist = min(g.distance(q, t) for t in others)
            t = g.target(
                q,
                s,
                [
                    t
                    for t in others
                    if g.distance(q, t) == dist <= g.reach(q)
                    and (t.hand or not t.has("kongcheng"))
                ],
            )
            a = g.respond(q, ("slash",), target=t) if t else None
            if a:
                slash(g, q, t, a)
            else:
                g.lose_hp(q)
    else:
        return False
    return True


def event(g, e, p, d):
    if e == "phase":
        ph = d["phase"]
        if ph == "start" and p.has("yinghun") and p.lost:
            q = g.target(p, "yinghun", g.others(p), friendly=True)
            if q:
                more = (
                    g.choose(p, "yinghun_choice", ("draw_more", "discard_more"))
                    == "draw_more"
                )
                g.draw(q, p.lost if more else 1)
                g.drop(q, 1 if more else p.lost)
        if ph == "draw" and p.has("zaiqi") and p.lost and g.invoke(p, "zaiqi"):
            for _ in range(p.lost):
                c = g.take()
                if c.suit == "heart":
                    g.discard.append(c)
                    g.heal(p)
                else:
                    p.hand.append(c)
            d["cancel"] = True
        if ph == "finish" and p.has("benghuai") and any(q.hp < p.hp for q in g.living):
            if g.choose(p, "benghuai", ("hp", "max_hp")) == "hp":
                g.lose_hp(p)
            else:
                p.max_hp -= 1
                p.hp = min(p.hp, p.max_hp)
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
            g.move(p, c, q.hand)
    if e == "damaged" and (p.has("fangzhu") or p.has("jilve") and p.marks["bear"]):
        q = g.target(p, "fangzhu", g.others(p))
        if q:
            if not p.has("fangzhu"):
                p.marks["bear"] -= 1
            g.draw(q, p.lost)
            q.face_up = not q.face_up
    if e == "dealt":
        q = d["target"]
        if (
            p.has("lieren")
            and d["action"]
            and d["action"].name in SLASH
            and q.alive
            and q.hand
            and p.hand
            and g.invoke(p, "lieren")
            and g.pindian(p, q)
        ):
            g.take_from(p, q, p.hand)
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
                        g.heal(lord)
    if e == "judged" and p.kingdom == "wei" and not p.red(d["card"]):
        for q in g.others(p):
            if q.has("songwei") and g.invoke(p, "songwei", target=q):
                g.draw(q, 1)
    if e == "death":
        for q in g.living:
            if q.has("xingshang") and g.invoke(q, "xingshang"):
                for c in list(p.cards):
                    g.move(p, c, q.hand)
    if e == "finished_card" and d["action"].name == "savage_assault":
        for q in g.others(p):
            if q.has("juxiang"):
                for c in d["action"].cards:
                    if c in g.discard and c.name == "savage_assault":
                        g.discard.remove(c)
                        q.hand.append(c)
