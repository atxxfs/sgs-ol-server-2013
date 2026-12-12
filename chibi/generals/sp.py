"""General definitions from sp-package.cpp."""

GENERALS = [
    ("yangxiu", "wei", 3, False, False, False, "jilei danlao"),
    ("gongsunzan", "qun", 4, False, False, False, "yicong"),
    ("yuanshu", "qun", 4, False, False, False, "yongsi weidi"),
    ("sp_diaochan", "qun", 3, True, True, False, "lijian biyue xuwei"),
    ("sp_sunshangxiang", "shu", 3, True, True, False, "jieyin xiaoji"),
    ("shenlvbu1", "god", 8, False, True, False, "mashu wushuang"),
    ("shenlvbu2", "god", 4, False, True, False, "mashu wushuang xiuluo shenwei shenji"),
    ("sp_guanyu", "wei", 4, False, False, False, "wusheng danji"),
    ("sp_caiwenji", "wei", 3, True, True, False, "beige duanchang"),
    ("sp_machao", "qun", 4, False, True, False, "mashu tieji"),
]

from .common import wake
from ..cards import category


def event(g, e, p, d):
    if e == "initial" and p.has("weidi"):
        from . import LORD_SKILLS

        p.skills.update(g.lord.skills & LORD_SKILLS)
    if e == "before_damage" and p.has("jilei") and d["source"] and g.invoke(p, "jilei"):
        kind = g.choose(p, "jilei_type", ("basic", "equip", "trick"))
        d["source"].turn.setdefault("jilei", set()).add(kind)
    if (
        e == "targeted"
        and p.has("danlao")
        and category(d["action"].name) == "trick"
        and d.get("count", len(d["action"].targets)) > 1
        and g.invoke(p, "danlao")
    ):
        g.draw(p, 1)
        d["cancel"] = True
    if e == "draw_count":
        if p.has("shenwei"):
            d["amount"] += 2
        if p.has("yongsi"):
            d["amount"] += len({q.kingdom for q in g.living})
    if e == "phase":
        if d["phase"] == "start":
            wake(
                g,
                p,
                "danji",
                len(p.hand) > p.hp and g.lord.general in ("caocao", "shencaocao"),
                "mashu",
            )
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
