"""General definitions from god.cpp."""

GENERALS = [
    ("shenguanyu", "god", 5, False, False, False, "wushen wuhun"),
    ("shenlumeng", "god", 3, False, False, False, "shelie gongxin"),
    (
        "shenzhouyu",
        "god",
        4,
        False,
        False,
        False,
        "qinyin greatyeyan mediumyeyan smallyeyan",
    ),
    ("shenzhugeliang", "god", 3, False, False, False, "qixing kuangfeng dawu"),
    ("shencaocao", "god", 3, False, False, False, "guixin feiying"),
    ("shenlubu", "god", 5, False, False, False, "kuangbao wumou wuqian shenfen"),
]

from itertools import combinations
from .common import active, choose_many
from ..cards import uses_instant_trick


def actions(g, p):
    if p.has("gongxin") and not p.used["gongxin"]:
        for q in g.others(p):
            if q.hand:
                yield active("gongxin", q)
    if p.has("wuqian") and not p.used["wuqian"] and p.marks["wrath"] >= 2:
        for q in g.others(p):
            yield active("wuqian", q)
    if p.has("shenfen") and p.marks["wrath"] >= 6 and not p.used["shenfen"]:
        yield active("shenfen")
    if p.has("smallyeyan") and not p.marks["flame"]:
        for n in (1, 2, 3):
            for group in combinations(g.living, n):
                yield active("smallyeyan", *group)
        if len({p.suit(c) for c in p.hand}) == 4:
            for q in g.living:
                yield active("greatyeyan", q)
                yield active("mediumyeyan", q)
                for t in g.others(q):
                    yield active("mediumyeyan", q, t)


def activate(g, p, s, ts, cost=None):
    if s == "gongxin":
        q = ts[0]
        hearts = [c for c in q.hand if q.suit(c) == "heart"]
        c = g.choose(p, s, [*hearts, None], True, target=q, visible_cards=tuple(q.hand))
        if c:
            g.move(
                q,
                c,
                g.pile
                if g.choose(p, "gongxin_dest", ("top", "discard")) == "top"
                else g.discard,
            )
    elif s in ("wuqian", "shenfen"):
        p.marks["wrath"] -= 2 if s == "wuqian" else 6
        if s == "wuqian":
            p.turn.setdefault("skills", set()).add("wushuang")
            p.turn.setdefault("wuqian", set()).add(ts[0])
        else:
            for q in g.others(p):
                g.damage(p, q, skill=s)
            for q in g.others(p):
                g.clear(q, q.equip.values())
            for q in g.others(p):
                g.drop(q, 4, q.hand, prompt="shenfen_discard", source=p)
            p.face_up = not p.face_up
    elif s in ("greatyeyan", "mediumyeyan", "smallyeyan"):
        p.marks["flame"] = 1
        g.notify("skill_spent", p, skill=s)
        if s != "smallyeyan":
            if cost is None:
                cost = [g.choose(p, s, [c for c in p.hand if p.suit(c) == suit])
                        for suit in ("heart", "diamond", "spade", "club")]
            g.discard_batch(p, cost)
            g.lose_hp(p, 3, skill=s, source=p)
        for i, q in enumerate(ts):
            g.damage(
                p,
                q,
                3 if s == "greatyeyan" else 2 if s == "mediumyeyan" and not i else 1,
                "fire",
                skill=s,
            )
    else:
        return False
    return True


def exchange(g, p):
    stars = p.piles["stars"]
    g.notify("exchange", p)
    kept = choose_many(g, p, "qixing_take", stars, 0, min(len(stars), len(p.hand)))
    cost = choose_many(g, p, "qixing_put", p.hand, len(kept), len(kept))
    for c in kept:
        g.move(p, c, p.hand, move_skill="qixing", move_source=p)
    for c in cost:
        g.move(p, c, stars, move_skill="qixing", move_source=p)


def clear_weather(g, p):
    for q, mark in getattr(p, "weather", []):
        q.marks[mark] = max(0, q.marks[mark] - 1)
    p.weather = []


def event(g, e, p, d):
    if e == "initial":
        if p.has("kuangbao"):
            p.marks["wrath"] = 2
            g.notify("invoked", p, skill="kuangbao")
        if p.has("qixing"):
            g.notify("invoked", p, skill="qixing")
            g.draw(p, 7)
            for c in list(p.hand[:7]):
                g.move(p, c, p.piles["stars"], move_skill="qixing", move_source=p)
            exchange(g, p)
    if e == "phase":
        ph = d["phase"]
        if ph == "start":
            clear_weather(g, p)
        if ph == "draw" and p.has("shelie") and g.invoke(p, "shelie"):
            shown = g.take_many(5)
            g.notify("show_cards", p, cards=shown, skill="shelie")
            for suit in dict.fromkeys(c.suit for c in shown):
                c = g.choose(p, "shelie_take", [x for x in shown if x.suit == suit])
                shown.remove(c)
                p.hand.append(c)
            g.discard.extend(shown)
            d["cancel"] = True
        if ph == "finish":
            for s, mark in (("kuangfeng", "gale"), ("dawu", "fog")):
                if p.has(s) and p.piles["stars"]:
                    targets = choose_many(
                        g,
                        p,
                        s,
                        g.living,
                        0,
                        1 if s == "kuangfeng" else len(p.piles["stars"]),
                    )
                    paid = choose_many(g, p, "discard_star", p.piles["stars"], len(targets), len(targets))
                    if targets:
                        g.notify("invoked", p, skill=s, targets=targets, cards=paid)
                    for q, c in zip(targets, paid):
                        g.move(p, c, g.discard, move_skill=s, move_source=p)
                        q.marks[mark] += 1
                        p.weather.append((q, mark))
    if e == "after_draw" and p.has("qixing"):
        exchange(g, p)
    if e in ("used", "responded") and p.has("wumou") and uses_instant_trick(d["action"]):
        g.notify("invoked", p, skill="wumou")
        if p.marks["wrath"] and g.choose(p, "wumou_mark", (True,), True):
            p.marks["wrath"] -= 1
        else:
            g.lose_hp(p, skill="wumou", source=p)
    if e in ("damaged", "dealt") and p.has("kuangbao"):
        p.marks["wrath"] += d["amount"]
        g.notify("invoked", p, skill="kuangbao")
    if e == "damage_done" and p.has("wuhun") and d["source"] and d["source"] is not p:
        d["source"].marks["nightmare"] += d["amount"]
        g.notify("invoked", p, skill="wuhun", target=d["source"])
    if e == "damaged" and p.has("guixin"):
        for _ in range(d["amount"]):
            if g.invoke(p, "guixin"):
                for q in g.others(p):
                    g.take_from(p, q, p.hand, delayed=True, skill="guixin")
                p.face_up = not p.face_up
    if e == "discarded" and p.turn.get("discarded_hand_count", len(d["cards"])) >= 2 and p.has("qinyin"):
        if not g.invoke(p, "qinyin"):
            return
        mode = g.choose(p, "qinyin", ("heal", "lose"))
        if mode:
            g.notify("skill_option", p, skill="qinyin", values=[int(mode == "heal")])
            for q in g.order():
                if mode == "heal":
                    g.heal(q, source=p, skill="qinyin")
                else:
                    g.lose_hp(q, source=p, skill="qinyin")
    if e == "death":
        clear_weather(g, p)
        if p.has("wuhun"):
            n = max((q.marks["nightmare"] for q in g.living), default=0)
            if n:
                tied = [q for q in g.living if q.marks["nightmare"] == n]
                q = tied[0] if len(tied) == 1 else g.target(p, "wuhun", tied, optional=False)
                g.notify("invoked", p, skill="wuhun", target=q)
                good = lambda c: c.name in ("peach", "god_salvation")
                survives = good(g.judge(q, "wuhun", good, harmful=True))
                for t in g.living:
                    t.marks.pop("nightmare", None)
                if not survives:
                    g.kill(q, None)
