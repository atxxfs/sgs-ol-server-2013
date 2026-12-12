"""General definitions from sp-package.cpp."""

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
    if e == "draw_count":
        if p.has("shenwei"):
            d["amount"] += 2
        if p.has("yongsi"):
            d["amount"] += len({q.kingdom for q in g.living})
    if e == "phase":
        if d["phase"] == "start":
            if p.has("xiuluo"):
                while p.delayed:
                    opts = [
                        (c, t)
                        for c in p.hand
                        for t in p.delayed.values()
                        if p.suit(c) == p.suit(t)
                    ]
                    choice = g.choose(p, "xiuluo", opts, True)
                    if not choice:
                        break
                    g.clear(p, choice)
        if d["phase"] == "discard" and p.has("yongsi"):
            g.drop(p, len({q.kingdom for q in g.living}))
