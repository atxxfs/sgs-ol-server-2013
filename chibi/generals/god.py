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
    ("shenzhaoyun", "god", 2, False, False, False, "juejing longhun"),
    ("shensimayi", "god", 4, False, False, False, "renjie baiyin lianpo"),
]

from itertools import combinations
from .common import active, choose_many, wake
from ..cards import DELAYED, category


def actions(g, p):
    if p.has("gongxin") and not p.used["gongxin"]:
        for q in g.others(p):
            if q.hand:
                yield active("gongxin", q)
    if p.has("wuqian") and p.marks["wrath"] >= 2:
        for q in g.others(p):
            yield active("wuqian", q)
    if p.has("shenfen") and p.marks["wrath"] >= 6 and not p.used["shenfen"]:
        yield active("shenfen")
    if p.has("jilve") and p.marks["bear"]:
        if not p.has("wansha"):
            yield active("jilve_wansha")
        if p.cards and not p.used["jilve_zhiheng"]:
            yield active("jilve_zhiheng")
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


def activate(g, p, s, ts):
    if s == "gongxin":
        q = ts[0]
        c = g.choose(p, s, [c for c in q.hand if q.suit(c) == "heart"], True)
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
                g.damage(p, q)
            for q in g.others(p):
                g.clear(q, q.equip.values())
            for q in g.others(p):
                g.drop(q, 4, q.hand)
            p.face_up = not p.face_up
    elif s.startswith("jilve_"):
        p.marks["bear"] -= 1
        if s == "jilve_wansha":
            p.turn.setdefault("skills", set()).add("wansha")
        else:
            cost = choose_many(g, p, s, p.cards, 1, len(p.cards))
            g.clear(p, cost)
            g.draw(p, len(cost))
    elif s in ("greatyeyan", "mediumyeyan", "smallyeyan"):
        p.marks["flame"] = 1
        if s != "smallyeyan":
            for suit in ("heart", "diamond", "spade", "club"):
                g.drop(p, 1, [c for c in p.hand if p.suit(c) == suit])
            g.lose_hp(p, 3)
        for i, q in enumerate(ts):
            g.damage(
                p,
                q,
                3 if s == "greatyeyan" else 2 if s == "mediumyeyan" and not i else 1,
                "fire",
            )
    else:
        return False
    return True


def exchange(g, p):
    stars = p.piles["stars"]
    kept = choose_many(g, p, "qixing_take", stars, 0, min(len(stars), len(p.hand)))
    cost = choose_many(g, p, "qixing_put", p.hand, len(kept), len(kept))
    for c in kept:
        g.move(p, c, p.hand)
    for c in cost:
        g.move(p, c, stars)


def clear_weather(g, p):
    for q, mark in getattr(p, "weather", []):
        q.marks[mark] = max(0, q.marks[mark] - 1)
    p.weather = []


def event(g, e, p, d):
    if e == "initial":
        if p.has("kuangbao"):
            p.marks["wrath"] = 2
        if p.has("qixing"):
            g.draw(p, 7)
            for c in list(p.hand[:7]):
                g.move(p, c, p.piles["stars"])
            exchange(g, p)
    if e == "phase":
        ph = d["phase"]
        if ph == "start":
            clear_weather(g, p)
            wake(g, p, "baiyin", p.marks["bear"] >= 4, "jilve")
        if ph == "draw" and p.has("shelie") and g.invoke(p, "shelie"):
            shown = g.take_many(5)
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
                    for q in targets:
                        c = g.choose(p, "discard_star", p.piles["stars"])
                        g.move(p, c, g.discard)
                        q.marks[mark] += 1
                        p.weather.append((q, mark))
    if e == "draw_count" and p.has("juejing"):
        d["amount"] += p.lost
    if e == "after_draw" and p.has("qixing"):
        exchange(g, p)
    if (
        e == "used"
        and category(d["action"].name) == "trick"
        and d["action"].name not in DELAYED
    ):
        if p.has("wumou"):
            if p.marks["wrath"] and g.invoke(p, "wumou_mark"):
                p.marks["wrath"] -= 1
            else:
                g.lose_hp(p)
        if p.has("jilve") and p.marks["bear"] and g.invoke(p, "jilve_jizhi"):
            p.marks["bear"] -= 1
            g.draw(p, 1)
    if e in ("damaged", "dealt") and p.has("kuangbao"):
        p.marks["wrath"] += d["amount"]
    if e == "damage_done" and p.has("wuhun") and d["source"] and d["source"] is not p:
        d["source"].marks["nightmare"] += d["amount"]
    if e == "damaged" and p.has("guixin"):
        for _ in range(d["amount"]):
            if g.invoke(p, "guixin"):
                for q in g.others(p):
                    g.take_from(p, q, p.hand, delayed=True)
                p.face_up = not p.face_up
    if e == "discarded" and len(d["cards"]) >= 2 and p.has("qinyin"):
        mode = g.choose(p, "qinyin", ("heal", "lose"), True)
        if mode:
            for q in g.order():
                if mode == "heal":
                    g.heal(q)
                else:
                    g.lose_hp(q)
    if e in ("discarded", "damaged") and p.has("renjie"):
        p.marks["bear"] += len(d["cards"]) if e == "discarded" else d["amount"]
    if e == "death":
        clear_weather(g, p)
        if p.has("wuhun"):
            n = max((q.marks["nightmare"] for q in g.living), default=0)
            if n:
                q = g.target(
                    p,
                    "wuhun",
                    [q for q in g.living if q.marks["nightmare"] == n],
                    optional=False,
                )
                good = lambda c: c.name in ("peach", "god_salvation")
                if not good(g.judge(q, "wuhun", good)):
                    g.kill(q, None)
        if d["source"] and d["source"].has("lianpo"):
            d["source"].turn["lianpo"] = True
    if e == "turn_end":
        for q in g.living:
            if q.turn.get("lianpo") and g.invoke(q, "lianpo"):
                g.extra.append(q)
