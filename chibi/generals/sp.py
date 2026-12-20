"""General definitions from sp-package.cpp."""

from ..cards import SLASH

GENERALS = [
    ("gongsunzan", "qun", 4, False, False, False, "yicong"),
    ("yuanshu", "qun", 4, False, False, False, "yongsi weidi"),
    ("sp_diaochan", "qun", 3, True, True, False, "lijian biyue"),
    ("sp_sunshangxiang", "shu", 3, True, True, False, "jieyin xiaoji"),
    ("shenlvbu1", "god", 8, False, True, False, "mashu wushuang"),
    ("shenlvbu2", "god", 4, False, True, False, "mashu wushuang xiuluo shenwei shenji"),
    ("sp_caiwenji", "wei", 3, True, True, False, "beige duanchang"),
    ("sp_machao", "qun", 4, False, True, False, "mashu tieji"),
]


def event(g, e, p, d):
    if e == "initial":
        if p.has("weidi") and p is not g.lord:
            from . import LORD_SKILLS

            if any(g.lord.has(skill) for skill in LORD_SKILLS):
                g.notify("invoked", p, skill="weidi")
    if e == "draw_count":
        if p.has("shenwei"):
            g.notify("invoked", p, skill="shenwei")
            d["amount"] += 2
        if p.has("yongsi"):
            g.notify("invoked", p, skill="yongsi")
            d["amount"] += len({q.kingdom for q in g.living})
    if (e == "used" and p.has("shenji") and "weapon" not in p.equip
            and d["action"].name in SLASH and len(d["action"].targets) > 1):
        g.notify("invoked", p, skill="shenji", targets=d["action"].targets)
    if e == "phase":
        if d["phase"] == "start":
            if p.has("xiuluo"):
                while p.delayed:
                    # XiuLuo.RequestFlowers uses the most recently placed judgment.
                    suit = p.suit(next(reversed(p.delayed.values())))
                    c = g.choose(p, "xiuluo", [x for x in p.hand if p.suit(x) == suit], True)
                    if not c:
                        break
                    g.notify("invoked", p, skill="xiuluo", cards=(c,))
                    matches = [t for t in p.delayed.values() if p.suit(t) == p.suit(c)]
                    t = matches[0] if len(matches) == 1 else g.choose(p, "xiuluo_judge", matches, suit=p.suit(c))
                    for card in (c, t):
                        g.move(p, card, g.discard, reason="discard", move_skill="xiuluo", move_source=p)
        if d["phase"] == "discard" and p.has("yongsi"):
            g.notify("invoked", p, skill="yongsi")
            g.drop(p, len({q.kingdom for q in g.living}), prompt="yongsi_discard", source=p)
