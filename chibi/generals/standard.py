"""General definitions from standard-generals.cpp."""
from itertools import combinations

GENERALS = [
    ("caocao", "wei", 4, False, False, True, "jianxiong hujia"),
    ("simayi", "wei", 3, False, False, False, "fankui guicai"),
    ("xiahoudun", "wei", 4, False, False, False, "ganglie"),
    ("zhangliao", "wei", 4, False, False, False, "tuxi"),
    ("xuchu", "wei", 4, False, False, False, "luoyi"),
    ("guojia", "wei", 3, False, False, False, "tiandu yiji"),
    ("zhenji", "wei", 3, True, False, False, "luoshen qingguo"),
    ("liubei", "shu", 4, False, False, True, "rende jijiang"),
    ("guanyu", "shu", 4, False, False, False, "wusheng"),
    ("zhangfei", "shu", 4, False, False, False, "paoxiao"),
    ("zhugeliang", "shu", 3, False, False, False, "guanxing kongcheng"),
    ("zhaoyun", "shu", 4, False, False, False, "longdan"),
    ("machao", "shu", 4, False, False, False, "tieji mashu"),
    ("huangyueying", "shu", 3, True, False, False, "jizhi qicai"),
    ("sunquan", "wu", 4, False, False, True, "zhiheng jiuyuan"),
    ("ganning", "wu", 4, False, False, False, "qixi"),
    ("lumeng", "wu", 4, False, False, False, "keji"),
    ("huanggai", "wu", 4, False, False, False, "kurou"),
    ("zhouyu", "wu", 3, False, False, False, "yingzi fanjian"),
    ("daqiao", "wu", 3, True, False, False, "guose liuli"),
    ("luxun", "wu", 3, False, False, False, "qianxun lianying"),
    ("sunshangxiang", "wu", 3, True, False, False, "jieyin xiaoji"),
    ("huatuo", "qun", 3, False, False, False, "qingnang jijiu"),
    ("lubu", "qun", 4, False, False, False, "wushuang"),
    ("diaochan", "qun", 3, True, False, False, "lijian biyue"),
]

from .common import active, choose_many, peek
from itertools import permutations
from ..cards import uses_instant_trick


def actions(g, p):
    for skill in (
        "zhiheng",
        "rende",
        "kurou",
        "qingnang",
        "jieyin",
        "fanjian",
        "lijian",
    ):
        if not p.has(skill):
            continue
        if skill not in ("kurou", "rende") and p.used[skill]:
            continue
        if skill == "rende" and g.hulao and p.used["given"] >= 2:
            continue
        if skill == "kurou" or skill == "zhiheng" and p.cards:
            yield active(skill)
        if skill == "lijian" and p.cards:
            males = [q for q in g.others(p) if not q.female]
            for q in males:
                for t in males:
                    if t is not q and (q.hand or not q.has("kongcheng")):
                        yield active(skill, q, t)
        for q in g.order(p):
            if (
                skill == "qingnang"
                and q.lost
                and p.hand
                or skill in ("rende", "fanjian")
                and q is not p
                and p.hand
                or skill == "jieyin"
                and q is not p
                and q.lost
                and not q.female
                and len(p.hand) >= 2
            ):
                yield active(skill, q)


def activate(g, p, s, ts, cost=None):
    q = ts[0] if ts else p
    if s == "rende":
        limit = 2 - p.used["given"] if g.hulao else len(p.hand)
        gifts = cost if cost is not None else choose_many(g, p, s, p.hand, 1, limit)
        for c in gifts:
            g.move(p, c, q.hand)
        before = p.used["given"]
        p.used["given"] += len(gifts)
        if before < 2 <= p.used["given"]:
            g.heal(p, source=p, skill=s)
    elif s == "kurou":
        g.lose_hp(p, skill=s, source=p)
        if p.alive:
            g.draw(p, 2)
    elif s == "fanjian":
        suit = g.choose(q, s, ("spade", "club", "heart", "diamond"), source=p)
        g.notify("fanjian_suit", q, suit=suit)
        c = g.rng.choice(p.hand)
        g.move(p, c, q.hand)
        g.notify("shown", q, card=c, skill=s)
        if c.suit == "spade" and q.has("hongyan"):
            g.notify("invoked", q, skill="hongyan")
        if suit != q.suit(c):
            g.damage(p, q, skill=s)
    else:
        return False
    return True


def event(g, e, p, d):
    if e in ("initial", "transformed"):
        # Passive distance/target restrictions apply continuously. Announce
        # them on acquisition, never while calculating the legal moves.
        skills = p.skills if e == "initial" else (d["skill"],)
        for skill in ("mashu", "qianxun", "feiying", "yicong"):
            if skill in skills:
                g.notify("invoked", p, skill=skill)
    if e == "used" and p.has("qicai"):
        a = d["action"]
        if (a.name in ("snatch", "supply_shortage") and a.targets
                and g.distance(p, a.targets[0]) > 1 + int(a.name == "supply_shortage" and p.has("duanliang"))):
            g.notify("invoked", p, skill="qicai")
    if e == "phase":
        ph = d["phase"]
        if ph == "start":
            if p.has("guanxing") and g.invoke(p, "guanxing"):
                peek(g, p, min(5, len(g.living)))
            while p.has("luoshen") and g.invoke(p, "luoshen"):
                c = g.judge(p, "luoshen", lambda c: not p.red(c))
                if p.red(c):
                    break
                if c in g.discard:
                    g.discard.remove(c)
                    p.hand.append(c)
        if ph == "draw" and p.has("tuxi"):
            available = [q for q in g.others(p) if q.hand]
            groups = [(q,) for q in available] + list(permutations(available, 2))
            targets = g.choose(p, "tuxi", groups, True)
            if targets:
                g.notify("tuxi", p, targets=targets)
                for q in targets:
                    if p.alive and q.alive and q.hand:
                        g.move(q, g.rng.choice(q.hand), p.hand, reason="transfer")
                d["cancel"] = True
        if (
            ph == "discard"
            and p.has("keji")
            and not p.used["attacked"]
            and g.invoke(p, "keji")
        ):
            d["cancel"] = True
        if ph == "finish" and p.has("biyue") and g.invoke(p, "biyue"):
            g.draw(p, 1)
    if e == "draw_count":
        if p.has("yingzi") and g.invoke(p, "yingzi"):
            d["amount"] += 1
        if p.has("luoyi") and g.invoke(p, "luoyi"):
            p.turn["luoyi"] = True
            d["amount"] -= 1
    if (
        e in ("used", "responded")
        and p.has("jizhi")
        and uses_instant_trick(d["action"])
        and g.invoke(p, "jizhi")
    ):
        g.draw(p, 1)
    if e == "lost" and p.alive:
        if (p.has("kongcheng") and d["zone"] == "hand" and not p.hand
                and d.get("last_in_batch", True)):
            g.notify("invoked", p, skill="kongcheng")
        if (
            p.has("lianying")
            and d["zone"] == "hand"
            and not p.hand
            and d.get("last_in_batch", True)
            and g.invoke(p, "lianying")
        ):
            g.draw(p, 1)
        if p.has("xiaoji") and d["zone"] == "equip" and g.invoke(p, "xiaoji"):
            g.draw(p, 2)
    if e != "damaged":
        return
    q = d["source"]
    if p.has("jianxiong") and d["action"] and g.invoke(p, "jianxiong"):
        for c in d["action"].cards:
            if c in g.table:
                g.table.remove(c)
                p.hand.append(c)
    if q and q.alive:
        if p.has("fankui") and q.cards and g.invoke(p, "fankui", target=q):
            g.take_from(p, q, p.hand, skill="fankui")
        if p.has("ganglie") and g.invoke(p, "ganglie", target=q):
            if p.suit(g.judge(p, "ganglie", lambda c: p.suit(c) != "heart")) != "heart":
                cost = g.choose(q, "ganglie_discard", combinations(q.hand, 2), True, source=p)
                if cost:
                    g.discard_batch(q, cost, move_skill="ganglie", move_source=p)
                else:
                    g.damage(p, q, skill="ganglie")
    if p.has("yiji"):
        for _ in range(d["amount"]):
            if g.invoke(p, "yiji"):
                cards = g.take_many(2)
                g.notify("show_cards", p, cards=cards, skill="yiji")
                while cards and g.others(p):
                    groups = [(c,) for c in cards]
                    if len(cards) == 2:
                        groups.append(tuple(cards))
                    group = g.choose(p, "yiji_cards", groups, True, visible_cards=tuple(cards))
                    if group is None:
                        break
                    t = g.target(p, "yiji_give", g.others(p), friendly=True, optional=False)
                    for c in group:
                        cards.remove(c)
                        t.hand.append(c)
                p.hand.extend(cards)
