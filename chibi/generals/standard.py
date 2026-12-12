"""General definitions from standard-generals.cpp."""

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
    ("sunshangxiang", "wu", 3, True, False, False, "chujia jieyin xiaoji"),
    ("huatuo", "qun", 3, False, False, False, "qingnang jijiu"),
    ("lubu", "qun", 4, False, False, False, "wushuang"),
    ("diaochan", "qun", 3, True, False, False, "lijian biyue tuoqiao"),
    ("zhibasunquan", "wu", 4, False, True, True, "zhiba jiuyuan"),
    ("wuxingzhuge", "shu", 3, False, True, False, "superguanxing kongcheng"),
    ("sujiang", "god", 5, False, True, False, ""),
    ("sujiangf", "god", 5, True, True, False, ""),
]

from .common import active, choose_many, peek
from ..cards import SLASH, DELAYED, category
from ..model import Action


def actions(g, p):
    for skill in (
        "zhiheng",
        "zhiba",
        "rende",
        "kurou",
        "qingnang",
        "jieyin",
        "fanjian",
        "lijian",
        "tuoqiao",
        "xuwei",
    ):
        if not p.has(skill):
            continue
        if skill not in ("kurou", "rende", "zhiba") and p.used[skill]:
            continue
        if skill in ("tuoqiao", "xuwei") and not p.used["change_costume"]:
            yield active(skill)
        if (
            skill == "kurou"
            or skill in ("zhiheng", "zhiba")
            and p.cards
            and p.used[skill] <= (p.lost if skill == "zhiba" else 0)
        ):
            yield active(skill)
        if skill == "lijian" and p.cards:
            males = [q for q in g.others(p) if not q.female]
            for q in males:
                for t in males:
                    if t is not q and (t.hand or not t.has("kongcheng")):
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


def activate(g, p, s, ts):
    q = ts[0] if ts else p
    if s in ("zhiheng", "zhiba"):
        cost = choose_many(g, p, s, p.cards, 1, len(p.cards))
        g.clear(p, cost)
        g.draw(p, len(cost))
    elif s == "rende":
        gifts = choose_many(g, p, s, p.hand, 1, len(p.hand))
        for c in gifts:
            g.move(p, c, q.hand)
        before = p.used["given"]
        p.used["given"] += len(gifts)
        if before < 2 <= p.used["given"]:
            g.heal(p)
    elif s == "kurou":
        g.lose_hp(p)
        if p.alive:
            g.draw(p, 2)
    elif s in ("qingnang", "jieyin"):
        g.drop(p, 2 if s == "jieyin" else 1, p.hand)
        g.heal(q, 1, p)
        if s == "jieyin":
            g.heal(p, 1, p)
    elif s == "fanjian":
        suit = g.choose(q, s, ("spade", "club", "heart", "diamond"))
        c = g.rng.choice(p.hand)
        g.move(p, c, q.hand)
        if suit != q.suit(c):
            g.damage(p, q)
    elif s == "lijian":
        from ..cards.tricks import duel

        g.drop(p, 1)
        duel(g, ts[0], ts[1], Action("duel", skill=s))
    elif s in ("tuoqiao", "xuwei"):
        p.used["change_costume"] += 1
        g.set_general(p, "sp_diaochan" if s == "tuoqiao" else "diaochan")
    else:
        return False
    return True


def event(g, e, p, d):
    if e == "initial" and p.has("chujia") and g.invoke(p, "chujia"):
        g.set_general(p, "sp_sunshangxiang", True)
    if e == "phase":
        ph = d["phase"]
        if ph == "start":
            if (p.has("guanxing") or p.has("superguanxing")) and g.invoke(
                p, "guanxing"
            ):
                peek(g, p, 5 if p.has("superguanxing") else min(5, len(g.living)))
            while p.has("luoshen") and g.invoke(p, "luoshen"):
                c = g.judge(p, "luoshen", lambda c: not p.red(c))
                if p.red(c):
                    break
                if c in g.discard:
                    g.discard.remove(c)
                    p.hand.append(c)
        if ph == "draw" and p.has("tuxi"):
            targets = [q for q in g.others(p) if q.hand]
            for q in choose_many(g, p, "tuxi", targets, 0, 2):
                g.take_from(p, q, p.hand, equip=False)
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
        and category(d["action"].name) == "trick"
        and d["action"].name not in DELAYED
        and g.invoke(p, "jizhi")
    ):
        g.draw(p, 1)
    if e == "lost" and p.alive:
        if (
            p.has("lianying")
            and d["zone"] == "hand"
            and not p.hand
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
        if p.has("fankui") and q.cards and g.invoke(p, "fankui"):
            g.take_from(p, q, p.hand)
        if p.has("ganglie") and g.invoke(p, "ganglie"):
            if p.suit(g.judge(p, "ganglie", lambda c: p.suit(c) != "heart")) != "heart":
                if len(q.hand) >= 2 and g.invoke(q, "ganglie_discard"):
                    g.drop(q, 2, q.hand)
                else:
                    g.damage(p, q)
    if p.has("yiji"):
        for _ in range(d["amount"]):
            if g.invoke(p, "yiji"):
                cards = g.take_many(2)
                for c in cards:
                    t = g.target(
                        p, "yiji_give", g.living, friendly=True, optional=False
                    )
                    t.hand.append(c)
